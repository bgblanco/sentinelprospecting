"""Hydrology analysis tasks for Sentinel Prospecting."""
from datetime import datetime, date, timedelta
from typing import Dict, List, Tuple, Optional
import numpy as np
import pandas as pd

from workers.celery_app import celery_app
from external.usgs_client import USGSClient
from database import SessionLocal
from models.spatial import Gauge, GaugeFlow
from sqlalchemy import and_


@celery_app.task(bind=True)
def update_gauge_flows(self, gauge_id: str) -> Dict:
    """Update flow data for a specific gauge."""

    self.update_state(state="PROGRESS", meta={"status": f"Fetching flows for {gauge_id}..."})

    client = USGSClient()
    db = SessionLocal()

    try:
        # Get latest flow date in database
        last_flow = db.query(GaugeFlow).filter(
            GaugeFlow.gauge_id == gauge_id
        ).order_by(GaugeFlow.date.desc()).first()

        if last_flow:
            start_date = last_flow.date + timedelta(days=1)
        else:
            # Fetch last year of data for new gauges
            start_date = date.today() - timedelta(days=365)

        # Fetch new flows
        flows_df = client.get_daily_flows(gauge_id, start_date)

        if flows_df.empty:
            return {"gauge_id": gauge_id, "new_flows": 0}

        # Calculate seasonal medians
        self.update_state(state="PROGRESS", meta={"status": "Calculating seasonal statistics..."})
        seasonal_stats = calculate_seasonal_medians(gauge_id, flows_df)

        # Calculate exceedance probabilities
        exceedance = calculate_exceedance_probabilities(gauge_id, flows_df)

        # Save to database
        self.update_state(state="PROGRESS", meta={"status": "Saving to database..."})
        new_count = 0

        for _, row in flows_df.iterrows():
            if pd.notna(row["discharge_cms"]):
                flow_date = row["date"].date() if hasattr(row["date"], 'date') else row["date"]
                day_of_year = flow_date.timetuple().tm_yday

                flow = GaugeFlow(
                    gauge_id=gauge_id,
                    date=flow_date,
                    discharge_cms=float(row["discharge_cms"]),
                    seasonal_median=seasonal_stats.get(day_of_year, row["discharge_cms"]),
                    q_exceedance=exceedance.get(flow_date, 0.5)
                )
                db.add(flow)
                new_count += 1

        db.commit()

        return {
            "gauge_id": gauge_id,
            "new_flows": new_count,
            "last_date": flows_df["date"].max().isoformat() if not flows_df.empty else None
        }

    finally:
        db.close()


@celery_app.task
def update_all_gauges() -> Dict:
    """Update flows for all gauges in the database."""

    db = SessionLocal()
    gauges = db.query(Gauge).all()
    db.close()

    results = []
    for gauge in gauges:
        result = update_gauge_flows.delay(gauge.id)
        results.append(result)

    # Wait for all tasks to complete
    updates = []
    for result in results:
        update = result.get(timeout=300)
        updates.append(update)

    return {
        "gauges_updated": len(updates),
        "total_new_flows": sum(u["new_flows"] for u in updates)
    }


def calculate_seasonal_medians(
    gauge_id: str,
    recent_flows: pd.DataFrame,
    window_days: int = 31
) -> Dict[int, float]:
    """Calculate seasonal median flows by day of year."""

    db = SessionLocal()

    # Get historical flows (last 10 years)
    ten_years_ago = date.today() - timedelta(days=3650)
    historical_flows = db.query(GaugeFlow).filter(
        and_(
            GaugeFlow.gauge_id == gauge_id,
            GaugeFlow.date >= ten_years_ago
        )
    ).all()
    db.close()

    # Combine with recent flows
    hist_data = [(f.date, f.discharge_cms) for f in historical_flows]
    hist_df = pd.DataFrame(hist_data, columns=["date", "discharge_cms"])

    all_flows = pd.concat([hist_df, recent_flows[["date", "discharge_cms"]]], ignore_index=True)
    all_flows["day_of_year"] = pd.to_datetime(all_flows["date"]).dt.dayofyear

    # Calculate rolling median for each day of year
    seasonal_medians = {}
    for day in range(1, 367):
        # Get flows within window
        start_day = (day - window_days // 2) % 366 or 366
        end_day = (day + window_days // 2) % 366 or 366

        if start_day <= end_day:
            mask = (all_flows["day_of_year"] >= start_day) & (all_flows["day_of_year"] <= end_day)
        else:  # Wrap around year boundary
            mask = (all_flows["day_of_year"] >= start_day) | (all_flows["day_of_year"] <= end_day)

        window_flows = all_flows[mask]["discharge_cms"]
        if not window_flows.empty:
            seasonal_medians[day] = float(window_flows.median())

    return seasonal_medians


def calculate_exceedance_probabilities(
    gauge_id: str,
    flows_df: pd.DataFrame
) -> Dict[date, float]:
    """Calculate flow exceedance probabilities."""

    db = SessionLocal()

    # Get all historical flows
    all_flows = db.query(GaugeFlow.discharge_cms).filter(
        GaugeFlow.gauge_id == gauge_id
    ).all()
    db.close()

    if not all_flows:
        return {}

    # Create flow duration curve
    historical_values = [f[0] for f in all_flows]
    historical_values.sort(reverse=True)
    n = len(historical_values)

    exceedance = {}
    for _, row in flows_df.iterrows():
        flow_date = row["date"].date() if hasattr(row["date"], 'date') else row["date"]
        discharge = row["discharge_cms"]

        # Find exceedance probability
        rank = sum(1 for v in historical_values if v >= discharge)
        exceedance[flow_date] = rank / n

    return exceedance


@celery_app.task
def detect_flow_windows(gauge_id: str) -> Dict:
    """Detect optimal prospecting windows based on flow patterns."""

    db = SessionLocal()

    # Get recent flows (last 6 months)
    six_months_ago = date.today() - timedelta(days=180)
    flows = db.query(GaugeFlow).filter(
        and_(
            GaugeFlow.gauge_id == gauge_id,
            GaugeFlow.date >= six_months_ago
        )
    ).order_by(GaugeFlow.date).all()

    gauge = db.query(Gauge).filter(Gauge.id == gauge_id).first()
    db.close()

    if not flows or len(flows) < 30:
        return {"gauge_id": gauge_id, "windows": [], "message": "Insufficient data"}

    # Convert to DataFrame
    df = pd.DataFrame([
        {
            "date": f.date,
            "discharge": f.discharge_cms,
            "seasonal_median": f.seasonal_median,
            "exceedance": f.q_exceedance
        }
        for f in flows
    ])

    # Find high flow events (above 75th percentile or bankfull)
    threshold = gauge.bankfull_cms if gauge and gauge.bankfull_cms else df["discharge"].quantile(0.75)
    high_flow_mask = df["discharge"] >= threshold

    windows = []
    current_window = None

    for i in range(len(df)):
        if i > 0 and high_flow_mask.iloc[i-1] and not high_flow_mask.iloc[i]:
            # End of high flow event - start of potential window
            peak_date = df.iloc[i-1]["date"]
            current_window = {
                "peak_date": peak_date,
                "peak_discharge": float(df.iloc[i-1]["discharge"]),
                "start_date": peak_date + timedelta(days=14),  # 2 weeks after peak
                "end_date": peak_date + timedelta(days=56),  # 8 weeks after peak
            }

        # Check if we're in optimal flow range (1.1-1.4x seasonal median)
        if current_window and df.iloc[i]["date"] >= current_window["start_date"]:
            seasonal_med = df.iloc[i]["seasonal_median"]
            current_discharge = df.iloc[i]["discharge"]

            if seasonal_med > 0:
                ratio = current_discharge / seasonal_med
                if 1.1 <= ratio <= 1.4:
                    current_window["current_ratio"] = float(ratio)
                    current_window["confidence"] = calculate_window_confidence(
                        df.iloc[i]["date"],
                        current_window["peak_date"],
                        ratio
                    )
                    windows.append(current_window)
                    current_window = None

    return {
        "gauge_id": gauge_id,
        "windows": windows,
        "current_discharge": float(df.iloc[-1]["discharge"]) if not df.empty else None,
        "threshold_discharge": float(threshold),
    }


def calculate_window_confidence(
    current_date: date,
    peak_date: date,
    flow_ratio: float
) -> float:
    """Calculate confidence score for a flow window."""

    days_since_peak = (current_date - peak_date).days

    # Triangular confidence based on days (peak at 28 days)
    if days_since_peak < 14:
        time_score = days_since_peak / 14
    elif days_since_peak <= 28:
        time_score = 1.0
    elif days_since_peak <= 56:
        time_score = max(0, 1 - (days_since_peak - 28) / 28)
    else:
        time_score = 0

    # Flow ratio score (optimal at 1.25x seasonal median)
    if flow_ratio < 1.1:
        ratio_score = flow_ratio / 1.1
    elif flow_ratio <= 1.25:
        ratio_score = 1.0
    elif flow_ratio <= 1.4:
        ratio_score = max(0, 1 - (flow_ratio - 1.25) / 0.15)
    else:
        ratio_score = max(0, 1 - (flow_ratio - 1.4) / 0.4)

    # Combined confidence
    confidence = 0.6 * time_score + 0.4 * ratio_score

    return float(confidence)


@celery_app.task
def find_nearby_gauges(lat: float, lon: float, radius_km: float = 50) -> List[Dict]:
    """Find gauges within radius of a point."""

    db = SessionLocal()

    # Use PostGIS for spatial query
    query = f"""
        SELECT id, name, lat, lon,
               ST_Distance(
                   ST_Transform(geom::geometry, 3857),
                   ST_Transform(ST_SetSRID(ST_Point({lon}, {lat}), 4326)::geometry, 3857)
               ) / 1000 as distance_km
        FROM gauges
        WHERE ST_DWithin(
            ST_Transform(geom::geometry, 3857),
            ST_Transform(ST_SetSRID(ST_Point({lon}, {lat}), 4326)::geometry, 3857),
            {radius_km * 1000}
        )
        ORDER BY distance_km
        LIMIT 10
    """

    result = db.execute(query)
    gauges = []

    for row in result:
        gauges.append({
            "id": row.id,
            "name": row.name,
            "lat": row.lat,
            "lon": row.lon,
            "distance_km": round(row.distance_km, 2)
        })

    db.close()
    return gauges