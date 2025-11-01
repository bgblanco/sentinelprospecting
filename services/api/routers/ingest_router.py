"""Data ingestion endpoints for LIDAR, claims, MRDS, etc."""
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, BackgroundTasks
from typing import List
import os
import json
import uuid
from datetime import datetime
from pathlib import Path
from sqlalchemy.orm import Session
import geopandas as gpd

from database import get_db
from models.spatial import (
    LidarTile, Claim, MrdsMine, UserUpload,
    ClaimStatus, ClaimType
)
from external.mlrs_client import MLRSClient
from workers.lidar_tasks import process_laz_file, process_geotiff_upload

router = APIRouter()


@router.post("/lidar")
async def upload_lidar(
    file: UploadFile = File(...),
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db)
):
    """Upload LIDAR data (LAZ/LAS or GeoTIFF)."""

    # Validate file type
    allowed_extensions = [".laz", ".las", ".tif", ".tiff", ".geotiff"]
    file_ext = Path(file.filename).suffix.lower()

    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type. Allowed: {', '.join(allowed_extensions)}"
        )

    # Save file
    file_id = str(uuid.uuid4())
    upload_dir = Path("/data/lidar")
    upload_dir.mkdir(parents=True, exist_ok=True)

    file_path = upload_dir / f"{file_id}{file_ext}"

    try:
        contents = await file.read()
        with open(file_path, 'wb') as f:
            f.write(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")

    # Create database entry
    upload_record = UserUpload(
        filename=file.filename,
        path=str(file_path),
        type="lidar",
        size_bytes=len(contents),
        metadata={"original_name": file.filename}
    )
    db.add(upload_record)

    # Create LIDAR tile entry
    tile = LidarTile(
        id=file_id,
        path=str(file_path),
        kind="LAZ" if file_ext in [".laz", ".las"] else "GeoTIFF",
        processed=False
    )
    db.add(tile)
    db.commit()

    # Queue processing task
    if file_ext in [".laz", ".las"]:
        background_tasks.add_task(
            process_laz_file,
            str(file_path),
            file_id
        )
        message = "LAZ file uploaded and queued for processing"
    else:
        # GeoTIFF processing
        file_type = "dsm"  # Assume DSM by default, could add parameter
        background_tasks.add_task(
            process_geotiff_upload,
            str(file_path),
            file_type,
            file_id
        )
        message = "GeoTIFF uploaded and queued for feature extraction"

    return {
        "success": True,
        "tile_id": file_id,
        "filename": file.filename,
        "message": message
    }


@router.post("/mlrs")
async def upload_claims_geojson(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """Upload MLRS claims as GeoJSON."""

    if not file.filename.endswith('.geojson') and not file.filename.endswith('.json'):
        raise HTTPException(status_code=400, detail="File must be GeoJSON")

    # Save file
    upload_dir = Path("/data/uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / f"claims_{datetime.now().strftime('%Y%m%d_%H%M%S')}.geojson"

    try:
        contents = await file.read()
        with open(file_path, 'wb') as f:
            f.write(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")

    # Parse and import claims
    try:
        client = MLRSClient()
        claims_data = client.load_geojson_claims(str(file_path))

        imported = 0
        updated = 0

        for claim_data in claims_data:
            # Check if claim exists
            existing = db.query(Claim).filter(Claim.id == claim_data["id"]).first()

            if existing:
                # Update existing claim
                existing.status = ClaimStatus(claim_data["status"])
                existing.geom = f"SRID=4326;{claim_data['geometry'].wkt}"
                updated += 1
            else:
                # Create new claim
                claim = Claim(
                    id=claim_data["id"],
                    serial=claim_data["serial"],
                    geom=f"SRID=4326;{claim_data['geometry'].wkt}",
                    status=ClaimStatus(claim_data["status"]),
                    type=ClaimType(claim_data["type"]) if claim_data["type"] else None,
                    claimant=claim_data["name"],
                    filed_date=claim_data["filed_date"]
                )
                db.add(claim)
                imported += 1

        db.commit()

        # Save upload record
        upload_record = UserUpload(
            filename=file.filename,
            path=str(file_path),
            type="claims",
            size_bytes=len(contents),
            processed=True,
            metadata={
                "imported": imported,
                "updated": updated
            }
        )
        db.add(upload_record)
        db.commit()

        return {
            "success": True,
            "imported": imported,
            "updated": updated,
            "total": len(claims_data),
            "message": f"Imported {imported} new claims, updated {updated} existing"
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process GeoJSON: {str(e)}")


@router.post("/mlrs/fetch")
async def fetch_claims_from_api(
    west: float,
    south: float,
    east: float,
    north: float,
    status: str = "active",
    db: Session = Depends(get_db)
):
    """Fetch claims directly from BLM MLRS API."""

    client = MLRSClient()

    try:
        claims_data = client.query_claims_by_bbox(
            west, south, east, north,
            claim_status=status
        )

        imported = 0
        for claim_data in claims_data:
            existing = db.query(Claim).filter(Claim.id == claim_data["id"]).first()

            if not existing:
                claim = Claim(
                    id=claim_data["id"],
                    serial=claim_data["serial"],
                    geom=f"SRID=4326;{claim_data['geometry'].wkt}",
                    status=ClaimStatus(status),
                    type=ClaimType(claim_data["type"]) if claim_data["type"] else None,
                    claimant=claim_data["name"],
                    filed_date=claim_data["filed_date"]
                )
                db.add(claim)
                imported += 1

        db.commit()

        return {
            "success": True,
            "imported": imported,
            "total": len(claims_data),
            "bbox": f"{west},{south},{east},{north}",
            "status": status
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"MLRS API error: {str(e)}")


@router.post("/mrds")
async def upload_mrds_mines(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """Upload MRDS mine data (GeoJSON or CSV)."""

    # Save file
    upload_dir = Path("/data/uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / f"mrds_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{file.filename}"

    try:
        contents = await file.read()
        with open(file_path, 'wb') as f:
            f.write(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")

    # Process based on file type
    imported = 0

    try:
        if file.filename.endswith(('.geojson', '.json')):
            # Load as GeoJSON
            gdf = gpd.read_file(file_path)

            for idx, row in gdf.iterrows():
                mine_id = row.get("ID", row.get("MRDS_ID", f"mrds_{idx}"))

                existing = db.query(MrdsMine).filter(MrdsMine.id == mine_id).first()

                if not existing:
                    mine = MrdsMine(
                        id=mine_id,
                        geom=f"SRID=4326;{row.geometry.wkt}",
                        name=row.get("NAME", row.get("mine_name", "")),
                        commodity=row.get("COMMODITY", row.get("commodity", "")),
                        start_year=row.get("START_YEAR"),
                        end_year=row.get("END_YEAR"),
                        production=row.get("PRODUCTION") if "PRODUCTION" in row else {}
                    )
                    db.add(mine)
                    imported += 1

        elif file.filename.endswith('.csv'):
            # Load as CSV with lat/lon columns
            import pandas as pd
            df = pd.read_csv(file_path)

            # Expect columns: id, name, lat, lon, commodity, etc
            for idx, row in df.iterrows():
                mine_id = row.get("ID", row.get("MRDS_ID", f"mrds_{idx}"))
                lat = float(row.get("LAT", row.get("LATITUDE", 0)))
                lon = float(row.get("LON", row.get("LONGITUDE", 0)))

                if lat and lon:
                    existing = db.query(MrdsMine).filter(MrdsMine.id == mine_id).first()

                    if not existing:
                        mine = MrdsMine(
                            id=mine_id,
                            geom=f"SRID=4326;POINT({lon} {lat})",
                            name=row.get("NAME", ""),
                            commodity=row.get("COMMODITY", ""),
                            start_year=row.get("START_YEAR") if pd.notna(row.get("START_YEAR")) else None,
                            end_year=row.get("END_YEAR") if pd.notna(row.get("END_YEAR")) else None,
                        )
                        db.add(mine)
                        imported += 1

        db.commit()

        # Save upload record
        upload_record = UserUpload(
            filename=file.filename,
            path=str(file_path),
            type="mrds",
            size_bytes=len(contents),
            processed=True,
            metadata={"imported": imported}
        )
        db.add(upload_record)
        db.commit()

        return {
            "success": True,
            "imported": imported,
            "message": f"Imported {imported} MRDS mine records"
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process file: {str(e)}")


@router.post("/waypoints")
async def upload_waypoints(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """Upload user waypoints (GeoJSON/GPX/CSV)."""

    # Save file
    upload_dir = Path("/data/uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / f"waypoints_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{file.filename}"

    try:
        contents = await file.read()
        with open(file_path, 'wb') as f:
            f.write(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")

    # Process waypoints
    # For MVP, just save the file
    upload_record = UserUpload(
        filename=file.filename,
        path=str(file_path),
        type="waypoints",
        size_bytes=len(contents),
        processed=False
    )
    db.add(upload_record)
    db.commit()

    return {
        "success": True,
        "filename": file.filename,
        "message": "Waypoints uploaded successfully"
    }