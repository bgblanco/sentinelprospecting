"""USGS NWIS API client for fetching gauge and flow data."""
import httpx
from datetime import datetime, timedelta, date
from typing import Dict, List, Optional, Tuple
import pandas as pd
from io import StringIO


class USGSClient:
    """Client for USGS National Water Information System (NWIS)."""

    BASE_URL = "https://waterservices.usgs.gov/nwis"
    INSTANT_URL = f"{BASE_URL}/iv"  # Instantaneous values
    DAILY_URL = f"{BASE_URL}/dv"  # Daily values
    SITE_URL = f"{BASE_URL}/site"

    def __init__(self):
        self.client = httpx.Client(timeout=30.0)

    def get_gauges_by_bbox(
        self,
        west: float,
        south: float,
        east: float,
        north: float
    ) -> List[Dict]:
        """Fetch gauges within a bounding box."""

        params = {
            "format": "rdb",  # Tab-delimited format
            "bBox": f"{west},{south},{east},{north}",
            "siteType": "ST",  # Stream gauges
            "siteStatus": "active",
            "hasDataTypeCd": "dv",  # Has daily values
            "parameterCd": "00060",  # Discharge parameter
        }

        response = self.client.get(self.SITE_URL, params=params)
        response.raise_for_status()

        # Parse RDB format
        lines = response.text.split('\n')
        data_lines = [l for l in lines if not l.startswith('#') and l.strip()]

        if len(data_lines) < 2:
            return []

        # Parse header and data
        df = pd.read_csv(
            StringIO('\n'.join(data_lines)),
            sep='\t',
            skiprows=1  # Skip data type row
        )

        gauges = []
        for _, row in df.iterrows():
            gauge = {
                "id": row.get("site_no"),
                "name": row.get("station_nm"),
                "lat": float(row.get("dec_lat_va", 0)),
                "lon": float(row.get("dec_long_va", 0)),
                "drainage_area_km2": float(row.get("drain_area_va", 0)) * 2.59,  # sq mi to sq km
                "huc_code": row.get("huc_cd"),
            }
            gauges.append(gauge)

        return gauges

    def get_gauge_info(self, gauge_id: str) -> Optional[Dict]:
        """Fetch detailed information for a specific gauge."""

        params = {
            "format": "rdb",
            "sites": gauge_id,
            "siteOutput": "expanded",
        }

        response = self.client.get(self.SITE_URL, params=params)
        if response.status_code != 200:
            return None

        lines = response.text.split('\n')
        data_lines = [l for l in lines if not l.startswith('#') and l.strip()]

        if len(data_lines) < 2:
            return None

        df = pd.read_csv(
            StringIO('\n'.join(data_lines)),
            sep='\t',
            skiprows=1
        )

        if df.empty:
            return None

        row = df.iloc[0]
        return {
            "id": row.get("site_no"),
            "name": row.get("station_nm"),
            "lat": float(row.get("dec_lat_va", 0)),
            "lon": float(row.get("dec_long_va", 0)),
            "drainage_area_km2": float(row.get("drain_area_va", 0)) * 2.59,
            "huc_code": row.get("huc_cd"),
            "state": row.get("state_cd"),
            "county": row.get("county_cd"),
        }

    def get_daily_flows(
        self,
        gauge_id: str,
        start_date: date,
        end_date: date = None
    ) -> pd.DataFrame:
        """Fetch daily discharge values for a gauge."""

        if end_date is None:
            end_date = date.today()

        params = {
            "format": "rdb",
            "sites": gauge_id,
            "startDT": start_date.isoformat(),
            "endDT": end_date.isoformat(),
            "parameterCd": "00060",  # Discharge in cfs
            "statCd": "00003",  # Mean
        }

        response = self.client.get(self.DAILY_URL, params=params)
        response.raise_for_status()

        # Parse RDB format
        lines = response.text.split('\n')
        data_lines = [l for l in lines if not l.startswith('#') and l.strip()]

        if len(data_lines) < 2:
            return pd.DataFrame()

        df = pd.read_csv(
            StringIO('\n'.join(data_lines)),
            sep='\t',
            skiprows=1,
            parse_dates=["datetime"],
        )

        # Filter and rename columns
        df = df[df["site_no"] == gauge_id].copy()

        # Find discharge column (format varies)
        discharge_cols = [c for c in df.columns if c.startswith("00060")]
        if discharge_cols:
            df["discharge_cfs"] = pd.to_numeric(df[discharge_cols[0]], errors='coerce')
            # Convert CFS to CMS (cubic feet/sec to cubic meters/sec)
            df["discharge_cms"] = df["discharge_cfs"] * 0.0283168

        df = df[["datetime", "discharge_cfs", "discharge_cms"]].copy()
        df.rename(columns={"datetime": "date"}, inplace=True)

        return df

    def get_recent_flows(
        self,
        gauge_id: str,
        days: int = 7
    ) -> pd.DataFrame:
        """Get recent instantaneous flow values."""

        params = {
            "format": "rdb",
            "sites": gauge_id,
            "period": f"P{days}D",
            "parameterCd": "00060,00065",  # Discharge and stage
        }

        response = self.client.get(self.INSTANT_URL, params=params)
        response.raise_for_status()

        lines = response.text.split('\n')
        data_lines = [l for l in lines if not l.startswith('#') and l.strip()]

        if len(data_lines) < 2:
            return pd.DataFrame()

        df = pd.read_csv(
            StringIO('\n'.join(data_lines)),
            sep='\t',
            skiprows=1,
            parse_dates=["datetime"],
        )

        # Process discharge
        discharge_cols = [c for c in df.columns if c.startswith("00060")]
        if discharge_cols:
            df["discharge_cfs"] = pd.to_numeric(df[discharge_cols[0]], errors='coerce')
            df["discharge_cms"] = df["discharge_cfs"] * 0.0283168

        # Process stage height
        stage_cols = [c for c in df.columns if c.startswith("00065")]
        if stage_cols:
            df["stage_ft"] = pd.to_numeric(df[stage_cols[0]], errors='coerce')
            df["stage_m"] = df["stage_ft"] * 0.3048

        columns_to_keep = ["datetime"]
        if "discharge_cms" in df.columns:
            columns_to_keep.extend(["discharge_cfs", "discharge_cms"])
        if "stage_m" in df.columns:
            columns_to_keep.extend(["stage_ft", "stage_m"])

        df = df[columns_to_keep].copy()
        df.rename(columns={"datetime": "date"}, inplace=True)

        return df

    def calculate_flow_statistics(
        self,
        gauge_id: str,
        years: int = 10
    ) -> Dict:
        """Calculate flow statistics for a gauge."""

        end_date = date.today()
        start_date = end_date - timedelta(days=years * 365)

        df = self.get_daily_flows(gauge_id, start_date, end_date)

        if df.empty:
            return {}

        # Calculate statistics
        stats = {
            "mean_discharge_cms": float(df["discharge_cms"].mean()),
            "median_discharge_cms": float(df["discharge_cms"].median()),
            "q10": float(df["discharge_cms"].quantile(0.1)),
            "q25": float(df["discharge_cms"].quantile(0.25)),
            "q50": float(df["discharge_cms"].quantile(0.5)),
            "q75": float(df["discharge_cms"].quantile(0.75)),
            "q90": float(df["discharge_cms"].quantile(0.9)),
            "min_discharge_cms": float(df["discharge_cms"].min()),
            "max_discharge_cms": float(df["discharge_cms"].max()),
        }

        # Calculate seasonal medians
        df["day_of_year"] = df["date"].dt.dayofyear
        seasonal_medians = df.groupby("day_of_year")["discharge_cms"].median()
        stats["seasonal_medians"] = seasonal_medians.to_dict()

        # Estimate bankfull discharge (typically around 1.5-year recurrence)
        # Rough approximation: Q75-Q90 range
        stats["estimated_bankfull_cms"] = (stats["q75"] + stats["q90"]) / 2

        return stats

    def find_high_flow_events(
        self,
        gauge_id: str,
        threshold_quantile: float = 0.75,
        min_duration_days: int = 2,
        lookback_days: int = 365
    ) -> List[Dict]:
        """Find recent high flow events above a threshold."""

        end_date = date.today()
        start_date = end_date - timedelta(days=lookback_days)

        df = self.get_daily_flows(gauge_id, start_date, end_date)

        if df.empty:
            return []

        # Calculate threshold
        threshold = df["discharge_cms"].quantile(threshold_quantile)

        # Find events above threshold
        df["above_threshold"] = df["discharge_cms"] >= threshold

        events = []
        in_event = False
        event_start = None
        peak_discharge = 0
        peak_date = None

        for idx, row in df.iterrows():
            if row["above_threshold"] and not in_event:
                # Start of event
                in_event = True
                event_start = row["date"]
                peak_discharge = row["discharge_cms"]
                peak_date = row["date"]

            elif row["above_threshold"] and in_event:
                # Continue event, track peak
                if row["discharge_cms"] > peak_discharge:
                    peak_discharge = row["discharge_cms"]
                    peak_date = row["date"]

            elif not row["above_threshold"] and in_event:
                # End of event
                in_event = False
                duration = (row["date"] - event_start).days

                if duration >= min_duration_days:
                    events.append({
                        "start_date": event_start,
                        "end_date": row["date"],
                        "peak_date": peak_date,
                        "peak_discharge_cms": float(peak_discharge),
                        "duration_days": duration,
                        "threshold_cms": float(threshold),
                    })

        return events

    def __del__(self):
        self.client.close()