
#!/usr/bin/env python3
"""
Demo data seeding script for Sentinel Prospecting.
Loads sample gauges, flows, rivers, claims, and MRDS data for California gold regions.
"""

import sys
import os
from datetime import date, datetime, timedelta
import random
import json
from pathlib import Path

# Add parent directory to path for imports
sys.path.append('/app')

from database import SessionLocal, engine, Base, init_db
from models.spatial import (
    Gauge, GaugeFlow, River, Confluence,
    MrdsMine, Claim, ClaimStatus, ClaimType
)
from shapely.geometry import Point, LineString, Polygon
import numpy as np


def create_tables():
    """Create all database tables."""
    print("Creating database tables...")
    Base.metadata.create_all(bind=engine)
    init_db()
    print("Tables created successfully!")


def seed_gauges():
    """Seed California gauges in gold-bearing regions."""
    db = SessionLocal()

    gauges_data = [
        # Northern California - Feather River System
        {
            "id": "11407000",
            "name": "Feather River at Oroville",
            "lat": 39.521,
            "lon": -121.547,
            "watershed": "Feather River",
            "bankfull_cms": 850.0,
            "drainage_area_km2": 9342.0
        },
        {
            "id": "11421000",
            "name": "Yuba River near Marysville",
            "lat": 39.140,
            "lon": -121.600,
            "watershed": "Yuba River",
            "bankfull_cms": 425.0,
            "drainage_area_km2": 3480.0
        },
        # Central Valley - American River
        {
            "id": "11446500",
            "name": "American River at Fair Oaks",
            "lat": 38.650,
            "lon": -121.230,
            "watershed": "American River",
            "bankfull_cms": 566.0,
            "drainage_area_km2": 4888.0
        },
        # Southern Sierra - Kings River
        {
            "id": "11222000",
            "name": "Kings River at Piedra",
            "lat": 36.820,
            "lon": -119.480,
            "watershed": "Kings River",
            "bankfull_cms": 283.0,
            "drainage_area_km2": 4460.0
        },
        # Stanislaus River
        {
            "id": "11303000",
            "name": "Stanislaus River at Ripon",
            "lat": 37.730,
            "lon": -121.120,
            "watershed": "Stanislaus River",
            "bankfull_cms": 340.0,
            "drainage_area_km2": 2700.0
        },
        # Merced River
        {
            "id": "11272500",
            "name": "Merced River near Stevinson",
            "lat": 37.320,
            "lon": -120.860,
            "watershed": "Merced River",
            "bankfull_cms": 198.0,
            "drainage_area_km2": 3410.0
        },
        # San Joaquin River
        {
            "id": "11274000",
            "name": "San Joaquin River near Newman",
            "lat": 37.350,
            "lon": -120.980,
            "watershed": "San Joaquin River",
            "bankfull_cms": 425.0,
            "drainage_area_km2": 7040.0
        },
    ]

    for gauge_data in gauges_data:
        existing = db.query(Gauge).filter(Gauge.id == gauge_data["id"]).first()
        if not existing:
            gauge = Gauge(
                id=gauge_data["id"],
                name=gauge_data["name"],
                lat=gauge_data["lat"],
                lon=gauge_data["lon"],
                geom=f"SRID=4326;POINT({gauge_data['lon']} {gauge_data['lat']})",
                watershed=gauge_data["watershed"],
                bankfull_cms=gauge_data["bankfull_cms"],
                drainage_area_km2=gauge_data["drainage_area_km2"]
            )
            db.add(gauge)
            print(f"Added gauge: {gauge_data['name']}")

    db.commit()
    db.close()
    print(f"Seeded {len(gauges_data)} gauges")


def seed_gauge_flows():
    """Generate synthetic flow data showing recent high flow events."""
    db = SessionLocal()
    gauges = db.query(Gauge).all()

    end_date = date.today()
    start_date = end_date - timedelta(days=365)

    for gauge in gauges:
        # Check if flows already exist
        existing = db.query(GaugeFlow).filter(
            GaugeFlow.gauge_id == gauge.id
        ).first()

        if not existing:
            # Generate synthetic flow pattern
            dates = []
            current = start_date
            while current <= end_date:
                dates.append(current)
                current += timedelta(days=1)

            # Create seasonal pattern with spring runoff
            base_flow = gauge.bankfull_cms * 0.3

            for d in dates:
                day_of_year = d.timetuple().tm_yday

                # Spring runoff pattern (April-June, days 90-180)
                if 90 <= day_of_year <= 180:
                    seasonal_mult = 1.5 + 0.8 * np.sin((day_of_year - 90) * np.pi / 90)
                else:
                    seasonal_mult = 0.7 + 0.3 * np.sin(day_of_year * 2 * np.pi / 365)

                # Add some noise
                noise = random.uniform(0.8, 1.2)

                # Simulate a high flow event 45 days ago
                days_ago = (end_date - d).days
                if 40 <= days_ago <= 50:
                    event_mult = 2.5  # Big storm event
                elif 30 <= days_ago <= 39:
                    event_mult = 1.8  # Recession
                elif 20 <= days_ago <= 29:
                    event_mult = 1.3  # Further recession (optimal window!)
                else:
                    event_mult = 1.0

                discharge = base_flow * seasonal_mult * noise * event_mult
                seasonal_median = base_flow * seasonal_mult

                flow = GaugeFlow(
                    gauge_id=gauge.id,
                    date=d,
                    discharge_cms=discharge,
                    seasonal_median=seasonal_median,
                    q_exceedance=random.uniform(0.1, 0.9)
                )
                db.add(flow)

            print(f"Generated flows for {gauge.name}")

    db.commit()
    db.close()
    print("Seeded gauge flows")


def seed_rivers():
    """Create sample river segments."""
    db = SessionLocal()

    # American River segment
    coords = [
        [-121.45, 38.65], [-121.42, 38.64], [-121.39, 38.645],
        [-121.36, 38.65], [-121.33, 38.655], [-121.30, 38.66],
        [-121.27, 38.655], [-121.24, 38.65], [-121.21, 38.645]
    ]

    river = River(
        geom=f"SRID=4326;{LineString(coords).wkt}",
        name="American River - Lower",
        basin="American River",
        order=4,
        gradient=0.002
    )
    db.add(river)

    # Yuba River segment
    coords = [
        [-121.60, 39.14], [-121.57, 39.135], [-121.54, 39.13],
        [-121.51, 39.125], [-121.48, 39.12], [-121.45, 39.115]
    ]

    river = River(
        geom=f"SRID=4326;{LineString(coords).wkt}",
        name="Yuba River - Lower",
        basin="Yuba River",
        order=4,
        gradient=0.003
    )
    db.add(river)

    db.commit()
    db.close()
    print("Seeded river segments")


def seed_confluences():
    """Add confluence points."""
    db = SessionLocal()

    confluences = [
        {
            "lat": 38.645, "lon": -121.38,
            "mainstem": "American River",
            "tributary": "Dry Creek",
            "trib_slope": 0.008,
            "main_slope": 0.002,
            "delta_slope": 0.006
        },
        {
            "lat": 39.125, "lon": -121.52,
            "mainstem": "Yuba River",
            "tributary": "Deer Creek",
            "trib_slope": 0.01,
            "main_slope": 0.003,
            "delta_slope": 0.007
        }
    ]

    for conf_data in confluences:
        conf = Confluence(
            geom=f"SRID=4326;POINT({conf_data['lon']} {conf_data['lat']})",
            mainstem=conf_data["mainstem"],
            tributary=conf_data["tributary"],
            trib_slope=conf_data["trib_slope"],
            main_slope=conf_data["main_slope"],
            delta_slope=conf_data["delta_slope"]
        )
        db.add(conf)

    db.commit()
    db.close()
    print("Seeded confluences")


def seed_mrds_mines():
    """Add historic gold mine locations."""
    db = SessionLocal()

    mines = [
        # American River area
        {"id": "MRDS001", "name": "Folsom Historic Dredge", "lat": 38.67, "lon": -121.15, "commodity": "Au"},
        {"id": "MRDS002", "name": "Sailor Bar Mine", "lat": 38.65, "lon": -121.25, "commodity": "Au"},
        {"id": "MRDS003", "name": "Mississippi Bar", "lat": 38.64, "lon": -121.20, "commodity": "Au"},
        # Yuba River area
        {"id": "MRDS004", "name": "Hammonton Dredge Field", "lat": 39.15, "lon": -121.55, "commodity": "Au"},
        {"id": "MRDS005", "name": "Marysville Gold Fields", "lat": 39.13, "lon": -121.58, "commodity": "Au"},
        # Kings River
        {"id": "MRDS006", "name": "Piedra Placer", "lat": 36.82, "lon": -119.47, "commodity": "Au"},
        # Stanislaus
        {"id": "MRDS007", "name": "Knights Ferry Placers", "lat": 37.82, "lon": -120.66, "commodity": "Au"},
    ]

    for mine_data in mines:
        existing = db.query(MrdsMine).filter(MrdsMine.id == mine_data["id"]).first()
        if not existing:
            mine = MrdsMine(
                id=mine_data["id"],
                geom=f"SRID=4326;POINT({mine_data['lon']} {mine_data['lat']})",
                name=mine_data["name"],
                commodity=mine_data["commodity"],
                start_year=random.randint(1850, 1920),
                end_year=random.randint(1930, 1970)
            )
            db.add(mine)

    db.commit()
    db.close()
    print(f"Seeded {len(mines)} MRDS mine locations")


def seed_claims():
    """Add sample mining claims (some active, some closed)."""
    db = SessionLocal()

    # Active claim near American River
    claim1_coords = [
        [-121.25, 38.64], [-121.24, 38.64], [-121.24, 38.645], [-121.25, 38.645], [-121.25, 38.64]
    ]
    claim1 = Claim(
        id="CA-BLM-001",
        serial="CAMC123456",
        geom=f"SRID=4326;{Polygon(claim1_coords).wkt}",
        status=ClaimStatus.ACTIVE,
        type=ClaimType.PLACER,
        claimant="Smith Mining Co",
        filed_date=date(2020, 3, 15)
    )

    # Closed claim
    claim2_coords = [
        [-121.55, 39.12], [-121.54, 39.12], [-121.54, 39.125], [-121.55, 39.125], [-121.55, 39.12]
    ]
    claim2 = Claim(
        id="CA-BLM-002",
        serial="CAMC654321",
        geom=f"SRID=4326;{Polygon(claim2_coords).wkt}",
        status=ClaimStatus.CLOSED,
        type=ClaimType.PLACER,
        claimant="Johnson Prospecting",
        filed_date=date(2015, 6, 1),
        expired_date=date(2022, 6, 1)
    )

    existing1 = db.query(Claim).filter(Claim.id == "CA-BLM-001").first()
    if not existing1:
        db.add(claim1)

    existing2 = db.query(Claim).filter(Claim.id == "CA-BLM-002").first()
    if not existing2:
        db.add(claim2)

    db.commit()
    db.close()
    print("Seeded sample claims")


def main():
    """Run all seeding functions."""
    print("=" * 50)
    print("Sentinel Prospecting Demo Data Seeder")
    print("Powered by sentinelpeaksolutions.com")
    print("=" * 50)

    # Create tables if needed
    create_tables()

    # Seed data
    print("\nSeeding demo data...")
    seed_gauges()
    seed_gauge_flows()
    seed_rivers()
    seed_confluences()
    seed_mrds_mines()
    seed_claims()

    print("\n" + "=" * 50)
    print("Demo data seeding complete!")
    print("You can now:")
    print("1. Draw a box on the map to generate targets")
    print("2. Click on targets to see details")
    print("3. Export targets as GPX/KML/GeoJSON/PDF")
    print("=" * 50)


if __name__ == "__main__":
    main()
