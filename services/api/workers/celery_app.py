"""Celery configuration for Sentinel Prospecting."""
import os
from celery import Celery

# Configure Celery
redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery(
    "sentinel_prospecting",
    broker=redis_url,
    backend=redis_url,
    include=[
        "workers.lidar_tasks",
        "workers.hydrology_tasks",
        "workers.scoring_tasks",
        "workers.export_tasks",
    ]
)

# Celery configuration
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=3600,  # 1 hour max per task
    task_soft_time_limit=3000,  # 50 min soft limit
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=50,
)