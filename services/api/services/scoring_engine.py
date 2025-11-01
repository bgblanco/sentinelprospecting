"""Sentinel Hotspot Index scoring engine."""
import numpy as np
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from shapely.geometry import Point, LineString, Polygon
from shapely.ops import nearest_points
from scipy.spatial import cKDTree
from sklearn.neighbors import KernelDensity

from database import SessionLocal
from models.spatial import (
    Target, River, Confluence, LidarFeature,
    MrdsMine, Claim, Gauge, GaugeFlow, TargetSource
)
from sqlalchemy import and_, func
from geoalchemy2.functions import ST_Distance, ST_DWithin, ST_Transform


@dataclass
class ScoringWeights:
    """Configurable weights for hotspot scoring components."""
    flow_window: float = 0.30
    confluence_bonus: float = 0.18
    inside_bend: float = 0.16
    lidar_bare_bar: float = 0.14
    historic_density: float = 0.12
    access_penalty: float = 0.06
    legal_risk: float = 0.04

    def validate(self):
        """Ensure weights are normalized."""
        total = (
            self.flow_window + self.confluence_bonus +
            self.inside_bend + self.lidar_bare_bar +
            self.historic_density + self.access_penalty + self.legal_risk
        )
        if not 0.99 <= total <= 1.01:
            raise ValueError(f"Weights must sum to 1.0, got {total}")


class SentinelScoringEngine:
    """Main scoring engine for prospecting targets."""

    def __init__(self, weights: Optional[ScoringWeights] = None):
        self.weights = weights or ScoringWeights()
        self.weights.validate()
        self.db = SessionLocal()

    def generate_targets_for_bbox(
        self,
        west: float,
        south: float,
        east: float,
        north: float,
        resolution_m: float = 100,
        use_lidar: bool = True,
        use_mrds: bool = True,
        min_score: float = 0.0
    ) -> List[Target]:
        """Generate and score targets within a bounding box."""

        targets = []

        # 1. Find confluences
        confluence_targets = self._find_confluence_targets(west, south, east, north)
        targets.extend(confluence_targets)

        # 2. Find inside bends
        bend_targets = self._find_inside_bend_targets(west, south, east, north)
        targets.extend(bend_targets)

        # 3. Add LIDAR features if available
        if use_lidar:
            lidar_targets = self._find_lidar_targets(west, south, east, north)
            targets.extend(lidar_targets)

        # 4. Score all targets
        for target in targets:
            self.score_target(target, use_mrds=use_mrds)

        # 5. Filter by minimum score
        targets = [t for t in targets if t.hotspot_index >= min_score]

        # 6. Save to database
        for target in targets:
            self.db.add(target)

        self.db.commit()

        return targets

    def score_target(
        self,
        target: Target,
        use_mrds: bool = True
    ) -> Target:
        """Calculate comprehensive hotspot index for a target."""

        lat = target.geom.y if hasattr(target.geom, 'y') else target.geom.centroid.y
        lon = target.geom.x if hasattr(target.geom, 'x') else target.geom.centroid.x

        # 1. Flow Window Score
        target.flow_window = self._calculate_flow_window_score(lat, lon, target)

        # 2. Confluence Bonus
        target.confluence_bonus = self._calculate_confluence_score(lat, lon)

        # 3. Inside Bend Score
        target.inside_bend = self._calculate_inside_bend_score(lat, lon)

        # 4. LIDAR Bar Score
        target.lidar_bare_bar = self._calculate_lidar_score(lat, lon)

        # 5. Historic Density Score
        if use_mrds:
            target.historic_density = self._calculate_mrds_density_score(lat, lon)
        else:
            target.historic_density = 0.0

        # 6. Access Penalty
        target.access_penalty = self._calculate_access_penalty(lat, lon)

        # 7. Legal Risk
        legal_status = self._calculate_legal_risk(lat, lon)
        target.legal_risk = legal_status["risk"]
        target.legal_ok = legal_status["legal_ok"]
        target.legal_notes = legal_status["notes"]

        # Calculate composite index (0-100)
        raw_score = (
            self.weights.flow_window * target.flow_window +
            self.weights.confluence_bonus * target.confluence_bonus +
            self.weights.inside_bend * target.inside_bend +
            self.weights.lidar_bare_bar * target.lidar_bare_bar +
            self.weights.historic_density * target.historic_density -
            self.weights.access_penalty * target.access_penalty -
            self.weights.legal_risk * target.legal_risk
        )

        target.hotspot_index = max(0, min(100, raw_score * 100))

        # Store detailed breakdown
        target.scores = {
            "flow_window": round(target.flow_window, 3),
            "confluence_bonus": round(target.confluence_bonus, 3),
            "inside_bend": round(target.inside_bend, 3),
            "lidar_bare_bar": round(target.lidar_bare_bar, 3),
            "historic_density": round(target.historic_density, 3),
            "access_penalty": round(target.access_penalty, 3),
            "legal_risk": round(target.legal_risk, 3),
            "composite": round(target.hotspot_index, 1)
        }

        return target

    def _calculate_flow_window_score(
        self,
        lat: float,
        lon: float,
        target: Target
    ) -> float:
        """Calculate flow window score based on current conditions."""

        # Find nearest gauge
        point = f"SRID=4326;POINT({lon} {lat})"
        nearest_gauge = self.db.query(
            Gauge.id,
            Gauge.name,
            ST_Distance(Gauge.geom, point).label("distance")
        ).order_by("distance").first()

        if not nearest_gauge:
            return 0.0

        target.nearest_gauge = nearest_gauge.id
        target.distance_to_gauge_km = nearest_gauge.distance * 111.0  # Rough deg to km

        # Get recent flows
        thirty_days_ago = date.today() - timedelta(days=30)
        recent_flows = self.db.query(GaugeFlow).filter(
            and_(
                GaugeFlow.gauge_id == nearest_gauge.id,
                GaugeFlow.date >= thirty_days_ago
            )
        ).order_by(GaugeFlow.date.desc()).all()

        if not recent_flows:
            return 0.0

        # Find last high flow event
        gauge = self.db.query(Gauge).filter(Gauge.id == nearest_gauge.id).first()
        threshold = gauge.bankfull_cms if gauge and gauge.bankfull_cms else 0

        if threshold == 0:
            # Estimate from flow history
            all_flows = [f.discharge_cms for f in recent_flows]
            threshold = np.percentile(all_flows, 75) if all_flows else 0

        # Find peak
        peak_date = None
        peak_discharge = 0

        for flow in recent_flows:
            if flow.discharge_cms >= threshold:
                if flow.discharge_cms > peak_discharge:
                    peak_discharge = flow.discharge_cms
                    peak_date = flow.date

        if not peak_date:
            return 0.0

        target.last_peak_date = peak_date

        # Calculate window score
        days_since_peak = (date.today() - peak_date).days

        # Optimal window: 14-56 days after peak
        if days_since_peak < 14:
            score = 0.0  # Too soon
        elif days_since_peak <= 28:
            score = (days_since_peak - 14) / 14  # Ramp up
        elif days_since_peak <= 42:
            score = 1.0  # Peak window
        elif days_since_peak <= 56:
            score = 1.0 - (days_since_peak - 42) / 14  # Ramp down
        else:
            score = max(0, 1.0 - (days_since_peak - 56) / 30)  # Decay

        # Adjust for current flow ratio
        current_flow = recent_flows[0]
        if current_flow.seasonal_median and current_flow.seasonal_median > 0:
            ratio = current_flow.discharge_cms / current_flow.seasonal_median
            if 1.1 <= ratio <= 1.4:
                ratio_mult = 1.0
            elif ratio < 1.1:
                ratio_mult = ratio / 1.1
            else:
                ratio_mult = max(0, 2.0 - ratio / 1.4)

            score *= ratio_mult

        # Set best window dates
        if peak_date:
            target.best_window = f"[{peak_date + timedelta(days=14)},{peak_date + timedelta(days=56)})"
            target.window_confidence = score

        return float(score)

    def _calculate_confluence_score(self, lat: float, lon: float) -> float:
        """Calculate score based on proximity to confluences."""

        point = f"SRID=4326;POINT({lon} {lat})"

        # Find nearest confluence
        nearest = self.db.query(
            Confluence,
            ST_Distance(Confluence.geom, point).label("distance")
        ).order_by("distance").first()

        if not nearest or not nearest.Confluence:
            return 0.0

        confluence = nearest.Confluence
        distance_m = nearest.distance * 111000  # Rough conversion

        # Score based on distance and slope differential
        if distance_m <= 150:
            distance_score = 1.0
        elif distance_m <= 500:
            distance_score = 1.0 - (distance_m - 150) / 350
        elif distance_m <= 1000:
            distance_score = 0.5 - (distance_m - 500) / 1000
        else:
            return 0.0

        # Bonus for steeper tributary entering flatter mainstem
        if confluence.delta_slope and confluence.delta_slope > 0:
            slope_bonus = min(1.0, confluence.delta_slope * 10)
        else:
            slope_bonus = 0.0

        score = distance_score * 0.7 + slope_bonus * 0.3

        return float(score)

    def _calculate_inside_bend_score(self, lat: float, lon: float) -> float:
        """Calculate score for inside bend positions."""

        point = f"SRID=4326;POINT({lon} {lat})"

        # Find nearest river segment
        nearest_river = self.db.query(
            River,
            ST_Distance(River.geom, point).label("distance")
        ).order_by("distance").first()

        if not nearest_river or not nearest_river.River:
            return 0.0

        river = nearest_river.River
        distance_m = nearest_river.distance * 111000

        if distance_m > 100:  # Too far from river
            return 0.0

        # Calculate curvature at nearest point
        # This is simplified - in production, pre-calculate curvature points
        try:
            line = river.geom
            if hasattr(line, 'coords'):
                coords = list(line.coords)
                if len(coords) >= 3:
                    # Simple curvature estimate from 3 nearest points
                    curvature = self._estimate_curvature(coords, Point(lon, lat))

                    if curvature > 0:  # Positive = inside bend
                        score = min(1.0, abs(curvature) * 100)
                    else:
                        score = 0.0
                else:
                    score = 0.0
            else:
                score = 0.0
        except:
            score = 0.0

        return float(score)

    def _estimate_curvature(
        self,
        coords: List[Tuple],
        point: Point
    ) -> float:
        """Estimate curvature at a point along a line."""

        if len(coords) < 3:
            return 0.0

        # Find nearest segment
        min_dist = float('inf')
        nearest_idx = 0

        for i in range(len(coords) - 1):
            seg = LineString([coords[i], coords[i + 1]])
            dist = seg.distance(point)
            if dist < min_dist:
                min_dist = dist
                nearest_idx = i

        # Calculate angle change
        if 0 < nearest_idx < len(coords) - 1:
            p1 = coords[nearest_idx - 1]
            p2 = coords[nearest_idx]
            p3 = coords[nearest_idx + 1]

            # Vector angles
            v1 = np.array([p2[0] - p1[0], p2[1] - p1[1]])
            v2 = np.array([p3[0] - p2[0], p3[1] - p2[1]])

            # Signed angle
            angle = np.arctan2(v2[1], v2[0]) - np.arctan2(v1[1], v1[0])

            # Normalize to [-pi, pi]
            if angle > np.pi:
                angle -= 2 * np.pi
            elif angle < -np.pi:
                angle += 2 * np.pi

            return angle

        return 0.0

    def _calculate_lidar_score(self, lat: float, lon: float) -> float:
        """Calculate score based on LIDAR-derived features."""

        point = f"SRID=4326;POINT({lon} {lat})"

        # Find nearby LIDAR features
        features = self.db.query(
            LidarFeature,
            ST_Distance(LidarFeature.geom, point).label("distance")
        ).filter(
            ST_DWithin(LidarFeature.geom, point, 0.0009)  # ~100m
        ).all()

        if not features:
            return 0.0

        # Weight by feature score and distance
        total_score = 0.0
        total_weight = 0.0

        for feature, distance in features:
            distance_m = distance * 111000
            weight = max(0, 1 - distance_m / 100)

            if feature.score:
                total_score += feature.score * weight
                total_weight += weight

        if total_weight > 0:
            return float(total_score / total_weight)

        return 0.0

    def _calculate_mrds_density_score(self, lat: float, lon: float) -> float:
        """Calculate historic mine density score."""

        point = f"SRID=4326;POINT({lon} {lat})"

        # Get gold mines within 5km
        mines = self.db.query(MrdsMine).filter(
            and_(
                MrdsMine.commodity.in_(['Au', 'GOLD', 'Gold']),
                ST_DWithin(MrdsMine.geom, point, 0.045)  # ~5km
            )
        ).all()

        if not mines:
            return 0.0

        # Calculate kernel density
        mine_points = np.array([[m.geom.x, m.geom.y] for m in mines])

        if len(mine_points) < 2:
            # Simple distance-based score for single mine
            dist = np.linalg.norm(mine_points[0] - np.array([lon, lat])) * 111
            return max(0, 1 - dist / 5)

        # KDE with Gaussian kernel
        kde = KernelDensity(kernel='gaussian', bandwidth=0.01)  # ~1km
        kde.fit(mine_points)

        density = np.exp(kde.score_samples([[lon, lat]]))[0]

        # Normalize (empirical max density)
        max_density = 10.0
        score = min(1.0, density / max_density)

        return float(score)

    def _calculate_access_penalty(self, lat: float, lon: float) -> float:
        """Calculate penalty based on distance to roads/access."""

        # Simplified version - in production, use OSM road data
        # For now, return low penalty
        return 0.1

    def _calculate_legal_risk(self, lat: float, lon: float) -> Dict:
        """Calculate legal risk from claims and land status."""

        point = f"SRID=4326;POINT({lon} {lat})"

        # Check active claims
        active_claims = self.db.query(Claim).filter(
            and_(
                Claim.status == 'active',
                ST_DWithin(Claim.geom, point, 0.0013)  # ~150m
            )
        ).all()

        # Direct intersection
        intersecting = []
        nearby = []

        for claim in active_claims:
            if claim.geom.contains(Point(lon, lat)):
                intersecting.append(claim)
            else:
                nearby.append(claim)

        if intersecting:
            return {
                "risk": 1.0,
                "legal_ok": False,
                "notes": f"Intersects {len(intersecting)} active claim(s)"
            }
        elif nearby:
            return {
                "risk": 0.5,
                "legal_ok": False,
                "notes": f"Within 150m of {len(nearby)} active claim(s)"
            }
        else:
            return {
                "risk": 0.0,
                "legal_ok": True,
                "notes": "No active claims detected"
            }

    def _find_confluence_targets(
        self,
        west: float,
        south: float,
        east: float,
        north: float
    ) -> List[Target]:
        """Find confluence-based targets."""

        bbox = f"SRID=4326;POLYGON(({west} {south},{east} {south},{east} {north},{west} {north},{west} {south}))"

        confluences = self.db.query(Confluence).filter(
            ST_DWithin(Confluence.geom, bbox, 0)
        ).all()

        targets = []
        for conf in confluences:
            # Place target 50-150m downstream
            target = Target(
                geom=conf.geom,
                name=f"Confluence: {conf.tributary} into {conf.mainstem}",
                source=TargetSource.CONFLUENCE
            )
            targets.append(target)

        return targets

    def _find_inside_bend_targets(
        self,
        west: float,
        south: float,
        east: float,
        north: float
    ) -> List[Target]:
        """Find inside bend targets."""

        bbox = f"SRID=4326;POLYGON(({west} {south},{east} {south},{east} {north},{west} {north},{west} {south}))"

        # Get rivers in bbox
        rivers = self.db.query(River).filter(
            ST_DWithin(River.geom, bbox, 0)
        ).all()

        targets = []
        for river in rivers:
            # Sample points along river and check curvature
            if hasattr(river.geom, 'coords'):
                coords = list(river.geom.coords)

                for i in range(1, len(coords) - 1):
                    curvature = self._estimate_curvature(
                        coords,
                        Point(coords[i])
                    )

                    if curvature > 0.01:  # Significant positive curvature
                        target = Target(
                            geom=f"SRID=4326;POINT({coords[i][0]} {coords[i][1]})",
                            name=f"Inside Bend on {river.name or 'Unknown River'}",
                            source=TargetSource.INSIDE_BEND
                        )
                        targets.append(target)

        return targets

    def _find_lidar_targets(
        self,
        west: float,
        south: float,
        east: float,
        north: float
    ) -> List[Target]:
        """Find LIDAR-based targets."""

        bbox = f"SRID=4326;POLYGON(({west} {south},{east} {south},{east} {north},{west} {north},{west} {south}))"

        # Get high-scoring LIDAR features
        features = self.db.query(LidarFeature).filter(
            and_(
                ST_DWithin(LidarFeature.geom, bbox, 0),
                LidarFeature.score >= 0.5
            )
        ).all()

        targets = []
        for feature in features:
            target = Target(
                geom=feature.geom,
                name=f"LIDAR {feature.type.value} Feature",
                source=TargetSource.LIDAR
            )
            targets.append(target)

        return targets

    def close(self):
        """Clean up database connection."""
        self.db.close()