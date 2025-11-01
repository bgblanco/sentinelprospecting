"""LIDAR processing tasks for Sentinel Prospecting."""
import os
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple, Optional

import numpy as np
import rasterio
from rasterio import features
from rasterio.enums import Resampling
import laspy
import geopandas as gpd
from shapely.geometry import shape, Point, Polygon
from scipy import ndimage
from scipy.ndimage import generic_filter
from sklearn.cluster import DBSCAN

from workers.celery_app import celery_app
from database import SessionLocal
from models.spatial import LidarTile, LidarFeature, FeatureType


@celery_app.task(bind=True)
def process_laz_file(
    self,
    file_path: str,
    tile_id: str,
    resolution: float = 1.0
) -> Dict:
    """Process LAZ/LAS file to extract DSM, DTM, and features."""

    self.update_state(state="PROGRESS", meta={"status": "Loading LAZ file..."})

    try:
        # Output paths
        base_path = Path(file_path).parent
        dsm_path = base_path / f"dsm_{tile_id}.tif"
        dtm_path = base_path / f"dtm_{tile_id}.tif"
        hillshade_path = base_path / f"hillshade_{tile_id}.tif"

        # Process with PDAL pipeline
        pipeline = create_pdal_pipeline(
            file_path,
            str(dsm_path),
            str(dtm_path),
            resolution
        )

        self.update_state(state="PROGRESS", meta={"status": "Running PDAL pipeline..."})
        run_pdal_pipeline(pipeline)

        # Generate hillshade
        self.update_state(state="PROGRESS", meta={"status": "Creating hillshade..."})
        create_hillshade(str(dsm_path), str(hillshade_path))

        # Extract features
        self.update_state(state="PROGRESS", meta={"status": "Extracting bar features..."})
        features = extract_bar_features(str(dsm_path), str(dtm_path))

        # Save to database
        self.update_state(state="PROGRESS", meta={"status": "Saving features to database..."})
        save_features_to_db(tile_id, features)

        return {
            "success": True,
            "tile_id": tile_id,
            "dsm_path": str(dsm_path),
            "dtm_path": str(dtm_path),
            "hillshade_path": str(hillshade_path),
            "features_count": len(features),
        }

    except Exception as e:
        self.update_state(
            state="FAILURE",
            meta={"status": f"Error processing LAZ: {str(e)}"}
        )
        raise


def create_pdal_pipeline(
    input_file: str,
    dsm_output: str,
    dtm_output: str,
    resolution: float
) -> str:
    """Create PDAL pipeline JSON for processing LAZ to rasters."""

    pipeline = {
        "pipeline": [
            {
                "type": "readers.las",
                "filename": input_file
            },
            {
                "type": "filters.assign",
                "assignment": "Classification[:]=0"
            },
            {
                "type": "filters.elm"  # Extended Local Minimum for ground
            },
            {
                "type": "filters.outlier",
                "method": "statistical",
                "mean_k": 8,
                "multiplier": 3.0
            },
            {
                "type": "filters.smrf",  # Simple Morphological Filter for ground
                "cell": 1.0,
                "slope": 0.2,
                "threshold": 0.45,
                "window": 16.0
            },
            # DSM (all points)
            {
                "type": "writers.gdal",
                "filename": dsm_output,
                "resolution": resolution,
                "output_type": "max",
                "window_size": 3
            },
            # DTM (ground only)
            {
                "type": "filters.range",
                "limits": "Classification[2:2]"  # Ground points only
            },
            {
                "type": "writers.gdal",
                "filename": dtm_output,
                "resolution": resolution,
                "output_type": "idw",  # Inverse distance weighting
            }
        ]
    }

    return json.dumps(pipeline)


def run_pdal_pipeline(pipeline_json: str) -> None:
    """Execute PDAL pipeline."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        f.write(pipeline_json)
        pipeline_file = f.name

    try:
        result = subprocess.run(
            ['pdal', 'pipeline', pipeline_file],
            capture_output=True,
            text=True,
            check=True
        )
    finally:
        os.unlink(pipeline_file)


def create_hillshade(dsm_path: str, output_path: str) -> None:
    """Create hillshade from DSM using GDAL."""
    subprocess.run([
        'gdaldem', 'hillshade',
        dsm_path, output_path,
        '-z', '1.0',
        '-s', '1.0',
        '-az', '315.0',
        '-alt', '45.0'
    ], check=True)


def extract_bar_features(
    dsm_path: str,
    dtm_path: str,
    min_area: float = 20.0,  # Square meters
    max_slope: float = 10.0,  # Degrees
) -> List[Dict]:
    """Extract potential gold-bearing bar features from LIDAR data."""

    extracted_features = []

    with rasterio.open(dsm_path) as dsm_src, rasterio.open(dtm_path) as dtm_src:
        # Read rasters
        dsm = dsm_src.read(1)
        dtm = dtm_src.read(1)
        transform = dsm_src.transform

        # Calculate height above ground
        height_diff = dsm - dtm

        # Calculate slope
        dy, dx = np.gradient(dsm)
        slope = np.arctan(np.sqrt(dx**2 + dy**2)) * 180 / np.pi

        # Calculate curvature (planform)
        dxx = np.gradient(dx, axis=1)
        dyy = np.gradient(dy, axis=0)
        curvature = dxx + dyy

        # Calculate roughness (standard deviation in 3x3 window)
        roughness = generic_filter(dsm, np.std, size=3)

        # Find potential bar areas
        # Criteria: low slope, positive curvature (convex), low roughness
        bar_mask = (
            (slope < max_slope) &
            (curvature > 0.01) &
            (roughness < 0.5) &
            (height_diff < 2.0)  # Close to ground level
        )

        # Convert to polygons
        shapes = features.shapes(
            bar_mask.astype(np.uint8),
            mask=bar_mask,
            transform=transform
        )

        for geom, value in shapes:
            if value == 1:
                poly = shape(geom)
                area = poly.area

                if area >= min_area:
                    # Sample values at centroid
                    centroid = poly.centroid
                    row, col = ~transform * (centroid.x, centroid.y)
                    row, col = int(row), int(col)

                    if 0 <= row < dsm.shape[0] and 0 <= col < dsm.shape[1]:
                        feature = {
                            "geometry": poly,
                            "type": FeatureType.BAR,
                            "area_m2": area,
                            "slope": float(slope[row, col]),
                            "curvature": float(curvature[row, col]),
                            "roughness": float(roughness[row, col]),
                            "elevation_m": float(dsm[row, col]),
                            "score": calculate_bar_score(
                                slope[row, col],
                                curvature[row, col],
                                roughness[row, col],
                                area
                            )
                        }
                        extracted_features.append(feature)

    return extracted_features


def calculate_bar_score(
    slope: float,
    curvature: float,
    roughness: float,
    area: float
) -> float:
    """Calculate quality score for a potential bar feature."""

    # Normalize components
    slope_score = max(0, 1 - (slope / 10))  # Lower slope is better
    curv_score = min(1, abs(curvature) * 10)  # Higher curvature is better
    rough_score = max(0, 1 - roughness)  # Lower roughness is better
    area_score = min(1, area / 100)  # Larger area is better

    # Weighted combination
    score = (
        0.3 * slope_score +
        0.2 * curv_score +
        0.2 * rough_score +
        0.3 * area_score
    )

    return float(score)


def save_features_to_db(tile_id: str, features: List[Dict]) -> None:
    """Save extracted features to database."""
    db = SessionLocal()

    try:
        for feature_data in features:
            feature = LidarFeature(
                tile_id=tile_id,
                geom=f"SRID=4326;{feature_data['geometry'].wkt}",
                type=feature_data["type"],
                area_m2=feature_data["area_m2"],
                slope=feature_data["slope"],
                curvature=feature_data["curvature"],
                roughness=feature_data["roughness"],
                elevation_m=feature_data["elevation_m"],
                score=feature_data["score"]
            )
            db.add(feature)

        db.commit()
    finally:
        db.close()


@celery_app.task
def process_geotiff_upload(
    file_path: str,
    file_type: str,  # "dsm", "dtm", or "hillshade"
    tile_id: str
) -> Dict:
    """Process uploaded GeoTIFF files directly."""

    if file_type in ["dsm", "dtm"]:
        # Extract features from DSM/DTM pair
        base_path = Path(file_path).parent
        dsm_path = base_path / f"dsm_{tile_id}.tif"
        dtm_path = base_path / f"dtm_{tile_id}.tif"

        if dsm_path.exists() and dtm_path.exists():
            features = extract_bar_features(str(dsm_path), str(dtm_path))
            save_features_to_db(tile_id, features)

            return {
                "success": True,
                "features_count": len(features)
            }

    return {"success": True, "message": f"Stored {file_type} file"}