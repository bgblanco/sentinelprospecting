"""Target generation and management endpoints."""
from fastapi import APIRouter, Query, Depends, HTTPException, BackgroundTasks
from typing import List, Optional, Dict
from uuid import UUID
from sqlalchemy.orm import Session
from pydantic import BaseModel

from database import get_db
from models.spatial import Target, TargetSource
from services.scoring_engine import SentinelScoringEngine, ScoringWeights

router = APIRouter()


class GenerateTargetsRequest(BaseModel):
    """Request model for target generation."""
    bbox: str  # "west,south,east,north"
    use_lidar: bool = True
    use_mrds: bool = True
    min_index: float = 0.0


class TargetUpdate(BaseModel):
    """Update model for target data."""
    visited: Optional[bool] = None
    found_color: Optional[bool] = None
    notes: Optional[str] = None


@router.get("/targets")
def get_targets(
    bbox: Optional[str] = Query(None, description="Bounding box: west,south,east,north"),
    min_index: float = Query(0, description="Minimum hotspot index"),
    legal_only: bool = Query(False, description="Only show legally accessible targets"),
    db: Session = Depends(get_db)
):
    """Get targets within bounding box."""

    query = db.query(Target)

    if bbox:
        try:
            coords = [float(x) for x in bbox.split(",")]
            if len(coords) != 4:
                raise ValueError("Invalid bbox format")
            west, south, east, north = coords

            # Filter by bbox
            bbox_wkt = f"POLYGON(({west} {south},{east} {south},{east} {north},{west} {north},{west} {south}))"
            query = query.filter(
                Target.geom.ST_Within(f"SRID=4326;{bbox_wkt}")
            )
        except:
            raise HTTPException(status_code=400, detail="Invalid bbox format")

    # Filter by minimum index
    query = query.filter(Target.hotspot_index >= min_index)

    # Filter by legal status
    if legal_only:
        query = query.filter(Target.legal_ok == True)

    # Order by hotspot index
    targets = query.order_by(Target.hotspot_index.desc()).limit(500).all()

    return {
        "count": len(targets),
        "targets": [
            {
                "id": str(t.id),
                "name": t.name,
                "lat": t.geom.y if hasattr(t.geom, 'y') else t.geom.centroid.y,
                "lon": t.geom.x if hasattr(t.geom, 'x') else t.geom.centroid.x,
                "hotspot_index": t.hotspot_index,
                "source": t.source.value if t.source else "unknown",
                "legal_ok": t.legal_ok,
                "nearest_gauge": t.nearest_gauge,
                "best_window": t.best_window,
                "scores": t.scores,
            }
            for t in targets
        ]
    }


@router.get("/targets/{target_id}")
def get_target_details(
    target_id: UUID,
    db: Session = Depends(get_db)
):
    """Get detailed information for a specific target."""

    target = db.query(Target).filter(Target.id == target_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Target not found")

    return {
        "id": str(target.id),
        "name": target.name,
        "lat": target.geom.y if hasattr(target.geom, 'y') else target.geom.centroid.y,
        "lon": target.geom.x if hasattr(target.geom, 'x') else target.geom.centroid.x,
        "source": target.source.value if target.source else "unknown",
        "hotspot_index": target.hotspot_index,
        "scores": target.scores,
        "flow_window": target.flow_window,
        "confluence_bonus": target.confluence_bonus,
        "inside_bend": target.inside_bend,
        "lidar_bare_bar": target.lidar_bare_bar,
        "historic_density": target.historic_density,
        "access_penalty": target.access_penalty,
        "legal_risk": target.legal_risk,
        "nearest_gauge": target.nearest_gauge,
        "distance_to_gauge_km": target.distance_to_gauge_km,
        "last_peak_date": target.last_peak_date.isoformat() if target.last_peak_date else None,
        "best_window": target.best_window,
        "window_confidence": target.window_confidence,
        "legal_ok": target.legal_ok,
        "legal_notes": target.legal_notes,
        "road_distance_km": target.road_distance_km,
        "access_notes": target.access_notes,
        "visited": target.visited,
        "visit_date": target.visit_date.isoformat() if target.visit_date else None,
        "notes": target.notes,
        "found_color": target.found_color,
        "created_at": target.created_at.isoformat() if target.created_at else None,
    }


@router.post("/targets/generate")
async def generate_targets(
    request: GenerateTargetsRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """Generate new targets for a bounding box."""

    try:
        coords = [float(x) for x in request.bbox.split(",")]
        if len(coords) != 4:
            raise ValueError("Invalid bbox format")
        west, south, east, north = coords
    except:
        raise HTTPException(status_code=400, detail="Invalid bbox format")

    # Initialize scoring engine
    engine = SentinelScoringEngine()

    try:
        # Generate targets synchronously for MVP
        # In production, this would be a Celery task
        targets = engine.generate_targets_for_bbox(
            west, south, east, north,
            use_lidar=request.use_lidar,
            use_mrds=request.use_mrds,
            min_score=request.min_index
        )

        return {
            "success": True,
            "generated": len(targets),
            "bbox": request.bbox,
            "message": f"Generated {len(targets)} targets"
        }
    finally:
        engine.close()


@router.patch("/targets/{target_id}")
def update_target(
    target_id: UUID,
    update: TargetUpdate,
    db: Session = Depends(get_db)
):
    """Update target information (visited, notes, etc)."""

    target = db.query(Target).filter(Target.id == target_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Target not found")

    # Update fields
    if update.visited is not None:
        target.visited = update.visited
        if update.visited:
            from datetime import date
            target.visit_date = date.today()

    if update.found_color is not None:
        target.found_color = update.found_color

    if update.notes is not None:
        target.notes = update.notes

    db.commit()

    return {
        "success": True,
        "message": "Target updated",
        "target_id": str(target_id)
    }


@router.delete("/targets/{target_id}")
def delete_target(
    target_id: UUID,
    db: Session = Depends(get_db)
):
    """Delete a target."""

    target = db.query(Target).filter(Target.id == target_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Target not found")

    db.delete(target)
    db.commit()

    return {
        "success": True,
        "message": "Target deleted",
        "target_id": str(target_id)
    }


@router.get("/targets/statistics")
def get_target_statistics(
    bbox: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """Get statistics about targets in an area."""

    query = db.query(Target)

    if bbox:
        try:
            coords = [float(x) for x in bbox.split(",")]
            west, south, east, north = coords
            bbox_wkt = f"POLYGON(({west} {south},{east} {south},{east} {north},{west} {north},{west} {south}))"
            query = query.filter(
                Target.geom.ST_Within(f"SRID=4326;{bbox_wkt}")
            )
        except:
            pass

    targets = query.all()

    if not targets:
        return {
            "total": 0,
            "avg_hotspot_index": 0,
            "legal_accessible": 0,
            "by_source": {},
            "visited": 0,
            "found_color": 0
        }

    return {
        "total": len(targets),
        "avg_hotspot_index": sum(t.hotspot_index for t in targets) / len(targets),
        "legal_accessible": sum(1 for t in targets if t.legal_ok),
        "by_source": {
            source: sum(1 for t in targets if t.source == source)
            for source in TargetSource
        },
        "visited": sum(1 for t in targets if t.visited),
        "found_color": sum(1 for t in targets if t.found_color),
    }