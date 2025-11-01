"""Database configuration for Sentinel Prospecting."""
import os
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/sentinel_prospecting"
)

# Create engine with PostGIS support
engine = create_engine(
    DATABASE_URL,
    poolclass=NullPool,  # Use NullPool for async compatibility
    echo=os.getenv("SQL_ECHO", "false").lower() == "true"
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    """Dependency to get database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    """Initialize database with PostGIS extensions."""
    with engine.connect() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        conn.execute("CREATE EXTENSION IF NOT EXISTS postgis_topology")
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")  # pgvector
        conn.commit()