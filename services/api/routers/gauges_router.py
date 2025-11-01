"""Gauge and flow data endpoints."""
from fastapi import APIRouter, Query, Depends, HTTPException, BackgroundTasks
from typing import List, Optional, Dict
from datetime import date, timedelta
from sqlalchemy.orm import Session

from database import get_db
from models.spatial import Gauge, GaugeFlow
from external.usgs_client import USGSClient
from workers.hydrology_tasks import update_gauge_flows, detect_flow_windows

router = APIRouter()


@router.get("/gauges")
def get_gauges(
    bbox: Optional[str] = Query(None, description="Bounding box: west,south,east,north"),
    db: Session = Depends(get_db)
):
    """Get gauges within bounding box or all gauges."""

    if bbox:
        try:
            coords = [float(x) for x in bbox.split(",")]
            if len(coords) != 4:
                raise ValueError("Invalid bbox format")
            west, south, east, north = coords
        except:
            raise HTTPException(status_code=400, detail="Invalid bbox format")

        # Query gauges within bbox using PostGIS
        query = f"""
            SELECT id, name, lat, lon, bankfull_cms, watershed
            FROM gauges
            WHERE geom && ST_MakeEnvelope({west}, {south}, {east}, {north}, 4326)
        """
        result = db.execute(query)
        gauges = [dict(row) for row in result]
    else:
        # Get all gauges
        gauges_db = db.query(Gauge).limit(100).all()
        gauges = [
            {
                "id": g.id,
                "name": g.name,
                "lat": g.lat,
                "lon": g.lon,
                "bankfull_cms": g.bankfull_cms,
                "watershed": g.watershed
            }
            for g in gauges_db
        ]

    return gauges


@router.get("/gauges/{gauge_id}")
def get_gauge_details(
    gauge_id: str,
    db: Session = Depends(get_db)
):
    """Get detailed information for a specific gauge."""

    gauge = db.query(Gauge).filter(Gauge.id == gauge_id).first()
    if not gauge:
        raise HTTPException(status_code=404, detail="Gauge not found")

    # Get recent flow
    latest_flow = db.query(GaugeFlow).filter(
        GaugeFlow.gauge_id == gauge_id
    ).order_by(GaugeFlow.date.desc()).first()

    return {
        "id": gauge.id,
        "name": gauge.name,
        "lat": gauge.lat,
        "lon": gauge.lon,
        "bankfull_cms": gauge.bankfull_cms,
        "watershed": gauge.watershed,
        "drainage_area_km2": gauge.drainage_area_km2,
        "latest_flow": {
            "date": latest_flow.date.isoformat() if latest_flow else None,
            "discharge_cms": latest_flow.discharge_cms if latest_flow else None,
            "seasonal_median": latest_flow.seasonal_median if latest_flow else None,
        } if latest_flow else None
    }


@router.get("/flows/{gauge_id}")
def get_flows(
    gauge_id: str,
    start: Optional[date] = Query(None),
    end: Optional[date] = Query(None),
    db: Session = Depends(get_db)
):
    """Get flow data for a gauge."""

    # Default to last 30 days if no dates specified
    if not end:
        end = date.today()
    if not start:
        start = end - timedelta(days=30)

    flows = db.query(GaugeFlow).filter(
        GaugeFlow.gauge_id == gauge_id,
        GaugeFlow.date >= start,
        GaugeFlow.date <= end
    ).order_by(GaugeFlow.date).all()

    return {
        "gauge_id": gauge_id,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "flows": [
            {
                "date": f.date.isoformat(),
                "discharge_cms": f.discharge_cms,
                "seasonal_median": f.seasonal_median,
                "q_exceedance": f.q_exceedance
            }
            for f in flows
        ]
    }


@router.post("/gauges/{gauge_id}/update")
async def update_gauge(
    gauge_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """Trigger flow data update for a gauge."""

    gauge = db.query(Gauge).filter(Gauge.id == gauge_id).first()
    if not gauge:
        raise HTTPException(status_code=404, detail="Gauge not found")

    # Queue update task
    background_tasks.add_task(update_gauge_flows, gauge_id)

    return {
        "message": f"Update queued for gauge {gauge_id}",
        "status": "pending"
    }


@router.get("/gauges/{gauge_id}/windows")
def get_flow_windows(
    gauge_id: str,
    db: Session = Depends(get_db)
):
    """Get optimal prospecting windows for a gauge."""

    result = detect_flow_windows(gauge_id)
    return result


@router.post("/gauges/import")
async def import_gauges_bbox(
    west: float = Query(...),
    south: float = Query(...),
    east: float = Query(...),
    north: float = Query(...),
    db: Session = Depends(get_db)
):
    """Import gauges from USGS for a bounding box."""

    client = USGSClient()

    try:
        gauges_data = client.get_gauges_by_bbox(west, south, east, north)

        imported = 0
        for gauge_data in gauges_data:
            # Check if gauge exists
            existing = db.query(Gauge).filter(Gauge.id == gauge_data["id"]).first()
            if not existing:
                gauge = Gauge(
                    id=gauge_data["id"],
                    name=gauge_data["name"],
                    lat=gauge_data["lat"],
                    lon=gauge_data["lon"],
                    geom=f"SRID=4326;POINT({gauge_data['lon']} {gauge_data['lat']})",
                    drainage_area_km2=gauge_data.get("drainage_area_km2")
                )
                db.add(gauge)
                imported += 1

        db.commit()

        return {
            "imported": imported,
            "total": len(gauges_data),
            "message": f"Imported {imported} new gauges"
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))