"""BLM MLRS API client for mining claims data."""
import httpx
import json
from typing import Dict, List, Optional, Tuple
from datetime import date
import geopandas as gpd
from shapely.geometry import Polygon, Point, shape
from shapely.ops import transform
import pyproj


class MLRSClient:
    """Client for BLM Mining Land Report System (MLRS)."""

    # MLRS REST endpoints
    BASE_URL = "https://gis.blm.gov/arcgis/rest/services"
    CLAIMS_SERVICE = f"{BASE_URL}/mining/BLM_Natl_MLRS/MapServer/0"  # Active mining claims
    CLOSED_CLAIMS_SERVICE = f"{BASE_URL}/mining/BLM_Natl_MLRS/MapServer/1"  # Closed claims

    def __init__(self):
        self.client = httpx.Client(timeout=60.0)

    def query_claims_by_bbox(
        self,
        west: float,
        south: float,
        east: float,
        north: float,
        claim_status: str = "active"
    ) -> List[Dict]:
        """Query mining claims within a bounding box."""

        # Choose service based on status
        service_url = self.CLAIMS_SERVICE if claim_status == "active" else self.CLOSED_CLAIMS_SERVICE

        # Create bbox geometry in Web Mercator
        bbox_poly = Polygon([
            [west, south],
            [east, south],
            [east, north],
            [west, north],
            [west, south]
        ])

        # Transform to Web Mercator (EPSG:3857) for ESRI services
        transformer = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
        bbox_mercator = transform(transformer.transform, bbox_poly)

        # Build query parameters
        params = {
            "where": "1=1",  # All features
            "geometry": json.dumps({
                "xmin": bbox_mercator.bounds[0],
                "ymin": bbox_mercator.bounds[1],
                "xmax": bbox_mercator.bounds[2],
                "ymax": bbox_mercator.bounds[3],
                "spatialReference": {"wkid": 3857}
            }),
            "geometryType": "esriGeometryEnvelope",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "*",
            "returnGeometry": "true",
            "f": "json",
            "outSR": 4326,  # Return in WGS84
        }

        # Query the service
        response = self.client.get(f"{service_url}/query", params=params)
        response.raise_for_status()

        data = response.json()

        if "error" in data:
            raise Exception(f"MLRS API Error: {data['error']}")

        claims = []
        for feature in data.get("features", []):
            claim = self._parse_claim_feature(feature, claim_status)
            if claim:
                claims.append(claim)

        return claims

    def query_claims_by_point(
        self,
        lat: float,
        lon: float,
        radius_meters: float = 500,
        claim_status: str = "active"
    ) -> List[Dict]:
        """Query claims near a point."""

        service_url = self.CLAIMS_SERVICE if claim_status == "active" else self.CLOSED_CLAIMS_SERVICE

        # Create buffer geometry
        point = Point(lon, lat)
        transformer = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
        point_mercator = transform(transformer.transform, point)
        buffer_mercator = point_mercator.buffer(radius_meters)

        params = {
            "where": "1=1",
            "geometry": json.dumps({
                "x": point_mercator.x,
                "y": point_mercator.y,
                "spatialReference": {"wkid": 3857}
            }),
            "geometryType": "esriGeometryPoint",
            "distance": radius_meters,
            "units": "esriSRUnit_Meter",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "*",
            "returnGeometry": "true",
            "f": "json",
            "outSR": 4326,
        }

        response = self.client.get(f"{service_url}/query", params=params)
        response.raise_for_status()

        data = response.json()
        claims = []

        for feature in data.get("features", []):
            claim = self._parse_claim_feature(feature, claim_status)
            if claim:
                claims.append(claim)

        return claims

    def _parse_claim_feature(self, feature: Dict, status: str) -> Optional[Dict]:
        """Parse ESRI feature into claim dictionary."""

        attrs = feature.get("attributes", {})
        geom = feature.get("geometry")

        if not geom:
            return None

        # Parse geometry (typically polygon rings)
        if "rings" in geom:
            # Convert ESRI rings to Shapely polygon
            rings = geom["rings"]
            if rings and len(rings) > 0:
                # First ring is exterior, rest are holes
                exterior = rings[0]
                holes = rings[1:] if len(rings) > 1 else None
                poly = Polygon(exterior, holes)
            else:
                return None
        else:
            return None

        # Extract claim attributes
        claim = {
            "id": attrs.get("CSE_DISP", attrs.get("CASE_SERIAL_NO")),
            "serial": attrs.get("CASE_SERIAL_NO"),
            "name": attrs.get("CLAIMANT_NAME", ""),
            "type": self._parse_claim_type(attrs.get("CASE_TYPE")),
            "status": status,
            "filed_date": self._parse_date(attrs.get("CASE_LAND_STATUS_DT")),
            "geometry": poly,
            "area_acres": attrs.get("GIS_ACRES", 0),
            "commodity": attrs.get("COMMODITY", ""),
            "township": attrs.get("TOWNSHIP", ""),
            "range": attrs.get("RANGE", ""),
            "section": attrs.get("SECTION", ""),
            "meridian": attrs.get("MERIDIAN", ""),
        }

        return claim

    def _parse_claim_type(self, case_type: str) -> str:
        """Parse claim type from MLRS case type."""
        if not case_type:
            return "unknown"

        case_type = case_type.upper()
        if "PLACER" in case_type:
            return "placer"
        elif "LODE" in case_type:
            return "lode"
        elif "MILL" in case_type:
            return "mill"
        elif "TUNNEL" in case_type:
            return "tunnel"
        else:
            return "other"

    def _parse_date(self, date_value) -> Optional[date]:
        """Parse date from MLRS timestamp."""
        if not date_value:
            return None

        # ESRI dates are often milliseconds since epoch
        if isinstance(date_value, (int, float)):
            try:
                from datetime import datetime
                return datetime.fromtimestamp(date_value / 1000).date()
            except:
                return None

        return None

    def load_geojson_claims(self, geojson_path: str) -> List[Dict]:
        """Load claims from an exported GeoJSON file (fallback method)."""

        try:
            gdf = gpd.read_file(geojson_path)

            claims = []
            for idx, row in gdf.iterrows():
                claim = {
                    "id": row.get("CSE_DISP", row.get("CASE_SERIAL_NO", f"claim_{idx}")),
                    "serial": row.get("CASE_SERIAL_NO"),
                    "name": row.get("CLAIMANT_NAME", ""),
                    "type": self._parse_claim_type(row.get("CASE_TYPE")),
                    "status": row.get("STATUS", "active"),
                    "filed_date": row.get("CASE_LAND_STATUS_DT"),
                    "geometry": row.geometry,
                    "area_acres": row.get("GIS_ACRES", 0),
                    "commodity": row.get("COMMODITY", ""),
                }
                claims.append(claim)

            return claims

        except Exception as e:
            raise Exception(f"Error loading GeoJSON: {str(e)}")

    def check_legal_status(
        self,
        lat: float,
        lon: float,
        check_radius: float = 150
    ) -> Dict:
        """Check if a location intersects any active claims."""

        # Query active claims
        active_claims = self.query_claims_by_point(lat, lon, check_radius, "active")

        # Check for direct intersection
        point = Point(lon, lat)
        intersecting_claims = []
        nearby_claims = []

        for claim in active_claims:
            if claim["geometry"].contains(point):
                intersecting_claims.append(claim)
            elif claim["geometry"].distance(point) < 0.0013:  # ~150m in degrees
                nearby_claims.append(claim)

        legal_status = {
            "legal_ok": len(intersecting_claims) == 0,
            "intersecting_claims": intersecting_claims,
            "nearby_claims": nearby_claims,
            "total_claims_checked": len(active_claims),
        }

        if intersecting_claims:
            legal_status["reason"] = f"Location intersects {len(intersecting_claims)} active claim(s)"
        elif nearby_claims:
            legal_status["reason"] = f"Location within 150m of {len(nearby_claims)} active claim(s)"
        else:
            legal_status["reason"] = "No active claims detected"

        return legal_status

    def export_claims_to_geojson(
        self,
        claims: List[Dict],
        output_path: str
    ) -> None:
        """Export claims to GeoJSON file."""

        features = []
        for claim in claims:
            feature = {
                "type": "Feature",
                "geometry": claim["geometry"].__geo_interface__,
                "properties": {
                    k: v for k, v in claim.items()
                    if k != "geometry"
                }
            }
            features.append(feature)

        geojson = {
            "type": "FeatureCollection",
            "features": features,
            "crs": {
                "type": "name",
                "properties": {"name": "EPSG:4326"}
            }
        }

        with open(output_path, 'w') as f:
            json.dump(geojson, f, indent=2, default=str)

    def __del__(self):
        self.client.close()