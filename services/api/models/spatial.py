"""Spatial models for Sentinel Prospecting."""
from enum import Enum
from datetime import date, datetime
from sqlalchemy import (
    Column, String, Float, Integer, Boolean, Date, DateTime,
    ForeignKey, Text, JSON, Enum as SQLEnum, Index
)
from sqlalchemy.dialects.postgresql import UUID, JSONB, DATERANGE
from sqlalchemy.orm import relationship
from geoalchemy2 import Geometry
from pgvector.sqlalchemy import Vector
from database import Base
from models.base import BaseModel

# Enums
class ClaimStatus(str, Enum):
    ACTIVE = "active"
    CLOSED = "closed"
    PENDING = "pending"

class ClaimType(str, Enum):
    PLACER = "placer"
    LODE = "lode"
    MILL = "mill"
    TUNNEL = "tunnel"

class FeatureType(str, Enum):
    BAR = "bar"
    BEDROCK_LINE = "bedrock_line"
    CREVICE_CLUSTER = "crevice_cluster"
    INSIDE_BEND = "inside_bend"
    CONFLUENCE = "confluence"

class TargetSource(str, Enum):
    CONFLUENCE = "confluence"
    INSIDE_BEND = "inside_bend"
    USER = "user"
    LIDAR = "lidar"
    ALGORITHM = "algorithm"

# Models
class Gauge(Base):
    """USGS stream gauge stations."""
    __tablename__ = "gauges"

    id = Column(String, primary_key=True)  # USGS gauge ID
    name = Column(String, nullable=False)
    lat = Column(Float, nullable=False)
    lon = Column(Float, nullable=False)
    geom = Column(Geometry("POINT", srid=4326), nullable=False)
    watershed = Column(String)
    basin = Column(String)
    bankfull_cms = Column(Float)  # Bankfull discharge in cubic meters/second
    drainage_area_km2 = Column(Float)

    # Relationships
    flows = relationship("GaugeFlow", back_populates="gauge", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_gauges_geom", "geom", postgresql_using="gist"),
        Index("idx_gauges_watershed", "watershed"),
    )

class GaugeFlow(Base):
    """Historical and real-time flow data for gauges."""
    __tablename__ = "gauge_flows"

    id = Column(UUID(as_uuid=True), primary_key=True)
    gauge_id = Column(String, ForeignKey("gauges.id"), nullable=False)
    date = Column(Date, nullable=False)
    discharge_cms = Column(Float, nullable=False)
    stage_m = Column(Float)  # Stage height in meters
    q_exceedance = Column(Float)  # Exceedance probability (0-1)
    seasonal_median = Column(Float)  # Seasonal median for this day of year

    # Relationships
    gauge = relationship("Gauge", back_populates="flows")

    __table_args__ = (
        Index("idx_gauge_flows_date", "gauge_id", "date"),
        Index("idx_gauge_flows_discharge", "discharge_cms"),
    )

class River(BaseModel):
    """River segments for analysis."""
    __tablename__ = "rivers"

    geom = Column(Geometry("LINESTRING", srid=4326), nullable=False)
    name = Column(String)
    basin = Column(String)
    order = Column(Integer)  # Strahler stream order
    gradient = Column(Float)  # Average gradient

    __table_args__ = (
        Index("idx_rivers_geom", "geom", postgresql_using="gist"),
        Index("idx_rivers_basin", "basin"),
    )

class Confluence(BaseModel):
    """River confluence points."""
    __tablename__ = "confluences"

    geom = Column(Geometry("POINT", srid=4326), nullable=False)
    mainstem = Column(String)
    tributary = Column(String)
    trib_slope = Column(Float)  # Tributary slope at junction
    main_slope = Column(Float)  # Mainstem slope at junction
    delta_slope = Column(Float)  # Slope difference (steeper entering flatter is good)

    __table_args__ = (
        Index("idx_confluences_geom", "geom", postgresql_using="gist"),
        Index("idx_confluences_delta", "delta_slope"),
    )

class LidarTile(BaseModel):
    """LIDAR data tiles and processing status."""
    __tablename__ = "lidar_tiles"

    bbox = Column(Geometry("POLYGON", srid=4326), nullable=False)
    path = Column(String, nullable=False)
    kind = Column(String)  # DSM, DTM, Hillshade, LAZ
    resolution_m = Column(Float)
    processed = Column(Boolean, default=False)
    processing_date = Column(DateTime)

    # Relationships
    features = relationship("LidarFeature", back_populates="tile")

    __table_args__ = (
        Index("idx_lidar_tiles_bbox", "bbox", postgresql_using="gist"),
    )

class LidarFeature(BaseModel):
    """Features extracted from LIDAR data."""
    __tablename__ = "lidar_features"

    geom = Column(Geometry("GEOMETRY", srid=4326), nullable=False)
    type = Column(SQLEnum(FeatureType), nullable=False)
    tile_id = Column(UUID(as_uuid=True), ForeignKey("lidar_tiles.id"))
    roughness = Column(Float)
    slope = Column(Float)
    curvature = Column(Float)
    elevation_m = Column(Float)
    area_m2 = Column(Float)
    score = Column(Float)  # Feature-specific score

    # Relationships
    tile = relationship("LidarTile", back_populates="features")

    __table_args__ = (
        Index("idx_lidar_features_geom", "geom", postgresql_using="gist"),
        Index("idx_lidar_features_type", "type"),
        Index("idx_lidar_features_score", "score"),
    )

class MrdsMine(Base):
    """USGS MRDS historic mine locations."""
    __tablename__ = "mrds_mines"

    id = Column(String, primary_key=True)  # MRDS ID
    geom = Column(Geometry("POINT", srid=4326), nullable=False)
    name = Column(String)
    commodity = Column(String)  # Primary commodity (Au, Ag, etc.)
    commodities = Column(JSONB)  # All commodities
    start_year = Column(Integer)
    end_year = Column(Integer)
    production = Column(JSONB)  # Production data if available

    __table_args__ = (
        Index("idx_mrds_mines_geom", "geom", postgresql_using="gist"),
        Index("idx_mrds_mines_commodity", "commodity"),
    )

class Claim(Base):
    """BLM MLRS mining claims."""
    __tablename__ = "claims"

    id = Column(String, primary_key=True)  # BLM claim ID
    geom = Column(Geometry("POLYGON", srid=4326), nullable=False)
    status = Column(SQLEnum(ClaimStatus), nullable=False)
    type = Column(SQLEnum(ClaimType))
    serial = Column(String)  # BLM serial number
    claimant = Column(String)
    filed_date = Column(Date)
    expired_date = Column(Date)

    __table_args__ = (
        Index("idx_claims_geom", "geom", postgresql_using="gist"),
        Index("idx_claims_status", "status"),
        Index("idx_claims_serial", "serial"),
    )

class Target(BaseModel):
    """Prospecting targets with scores."""
    __tablename__ = "targets"

    geom = Column(Geometry("POINT", srid=4326), nullable=False)
    name = Column(String)
    source = Column(SQLEnum(TargetSource), nullable=False)

    # Scoring components (all 0-1 normalized)
    flow_window = Column(Float, default=0)
    confluence_bonus = Column(Float, default=0)
    inside_bend = Column(Float, default=0)
    lidar_bare_bar = Column(Float, default=0)
    historic_density = Column(Float, default=0)
    access_penalty = Column(Float, default=0)
    legal_risk = Column(Float, default=0)

    # Composite score
    hotspot_index = Column(Float, nullable=False)  # 0-100
    scores = Column(JSONB)  # Detailed scoring breakdown

    # Flow window data
    nearest_gauge = Column(String, ForeignKey("gauges.id"))
    distance_to_gauge_km = Column(Float)
    last_peak_date = Column(Date)
    best_window = Column(DATERANGE)  # PostgreSQL date range
    window_confidence = Column(Float)  # 0-1

    # Legal and access
    legal_ok = Column(Boolean, default=True)
    legal_notes = Column(Text)
    road_distance_km = Column(Float)
    access_notes = Column(Text)

    # User data
    visited = Column(Boolean, default=False)
    visit_date = Column(Date)
    notes = Column(Text)
    found_color = Column(Boolean)

    __table_args__ = (
        Index("idx_targets_geom", "geom", postgresql_using="gist"),
        Index("idx_targets_hotspot", "hotspot_index"),
        Index("idx_targets_source", "source"),
        Index("idx_targets_legal", "legal_ok"),
    )

class Note(BaseModel):
    """Research notebook entries with semantic search."""
    __tablename__ = "notes"

    title = Column(String, nullable=False)
    markdown = Column(Text, nullable=False)
    vectors = Column(Vector(1536))  # OpenAI embeddings dimension
    bbox = Column(Geometry("POLYGON", srid=4326))  # Associated map region
    tags = Column(JSONB)
    attachments = Column(JSONB)  # File paths/URLs

    __table_args__ = (
        Index("idx_notes_bbox", "bbox", postgresql_using="gist"),
        Index("idx_notes_vectors", "vectors", postgresql_using="ivfflat"),
    )

class UserUpload(BaseModel):
    """Track user-uploaded files."""
    __tablename__ = "user_uploads"

    filename = Column(String, nullable=False)
    path = Column(String, nullable=False)
    type = Column(String)  # geojson, csv, laz, geotiff
    size_bytes = Column(Integer)
    processed = Column(Boolean, default=False)
    metadata = Column(JSONB)