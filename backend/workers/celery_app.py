"""Celery application instance — used for async enrichment, periodic jobs, and scheduled tasks.

Beat schedule configuration:

.. code-block:: python

    celery -A workers.celery_app beat --loglevel=info
    celery -A workers.celery_app worker --loglevel=info
"""

from celery import Celery
from celery.schedules import crontab

from core.config import settings

celery_app = Celery(
    "soc_intel",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    # ── Beat schedule ────────────────────────────────────────────────
    beat_schedule={
        "cleanup-stale-incidents": {
            "task": "workers.periodic_tasks.cleanup_stale_incidents",
            "schedule": 1800,  # Every 30 minutes
            "options": {"expires": 1200},  # Skip if worker is backlogged
        },
        "recheck-iocs": {
            "task": "workers.periodic_tasks.scheduled_ioc_recheck",
            "schedule": 3600,  # Every 60 minutes
            "options": {"expires": 1800},
        },
        "check-sla-breaches": {
            "task": "workers.periodic_tasks.check_sla_breaches",
            "schedule": 300,  # Every 5 minutes
            "options": {"expires": 240},
        },
        "check-incident-escalations": {
            "task": "workers.periodic_tasks.check_incident_escalations",
            "schedule": 300,  # Every 5 minutes
            "options": {"expires": 240},
        },
        "check-analyst-overload": {
            "task": "workers.periodic_tasks.check_analyst_overload",
            "schedule": 300,  # Every 5 minutes
            "options": {"expires": 240},
        },
        # ── Optional: Nightly full IOC re-check ──────────────────────
        # Uncomment for a more thorough re-check once per day:
        # "recheck-iocs-deep": {
        #     "task": "workers.periodic_tasks.scheduled_ioc_recheck",
        #     "schedule": crontab(hour=3, minute=0),  # 03:00 UTC daily
        #     "options": {"expires": 3600},
        # },
    },
)
