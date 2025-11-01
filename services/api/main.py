
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from typing import List, Optional, Dict
from datetime import date
import os

from database import init_db, engine, Base
from routers import gauges_router, targets_router, ingest_router, export_router

# Create FastAPI app
app = FastAPI(
    title="Sentinel Prospecting API",
    description="Powered by sentinelpeaksolutions.com",
    version="1.0.0"
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(gauges_router.router, prefix="/api", tags=["Gauges"])
app.include_router(targets_router.router, prefix="/api", tags=["Targets"])
app.include_router(ingest_router.router, prefix="/api/ingest", tags=["Data Ingestion"])
app.include_router(export_router.router, prefix="/api", tags=["Export"])

@app.on_event("startup")
async def startup():
    """Initialize database on startup."""
    # Create tables if they don't exist
    Base.metadata.create_all(bind=engine)
    # Initialize PostGIS extensions
    init_db()
    # Create data directories
    os.makedirs("/data/uploads", exist_ok=True)
    os.makedirs("/data/exports", exist_ok=True)
    os.makedirs("/data/lidar", exist_ok=True)

@app.get("/")
def root():
    return {
        "name": "Sentinel Prospecting API",
        "powered_by": "sentinelpeaksolutions.com",
        "version": "1.0.0"
    }

@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "Sentinel Prospecting"
    }
