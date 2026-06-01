"""Analytics API routes — workload visibility and performance metrics.

Provides:
* ``GET /analytics/workload`` — enhanced workload with heatmap, SLA risk, resolution stats
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from services.analytics.workload_service import OVERLOAD_THRESHOLD, WorkloadAnalyticsService
from services.auth import require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["analytics"])


# ── Schemas ───────────────────────────────────────────────────────────


class SeverityCounts(BaseModel):
    """Breakdown of active incidents by severity level."""
    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0


class AnalystAnalyticsItem(BaseModel):
    """Full analytics for a single analyst."""
    analyst_id: str
    analyst_email: str
    analyst_name: str | None = None
    role: str

    # Current load
    total_active: int = 0
    open_count: int = 0
    investigating_count: int = 0

    # Severity breakdown (heatmap)
    severity_counts: SeverityCounts = SeverityCounts()

    # Resolution performance
    avg_resolution_hours: float | None = None
    resolved_count: int = 0

    # SLA risk
    active_within_sla: int = 0
    active_sla_at_risk: int = 0
    active_sla_breached: int = 0

    # Classification
    risk_level: str = "normal"  # "overloaded" | "normal" | "idle"
    is_overloaded: bool = False
    is_idle: bool = False
    last_active_at: str | None = None


class WorkloadAnalyticsResponse(BaseModel):
    """Response containing all analyst analytics."""
    items: list[AnalystAnalyticsItem]
    total: int
    overloaded_count: int
    idle_count: int
    overload_threshold: int = OVERLOAD_THRESHOLD


# ── Endpoints ─────────────────────────────────────────────────────────


@router.get("/analytics/workload", response_model=WorkloadAnalyticsResponse)
async def get_workload_analytics(
    severity: str | None = Query(None, description="Filter by severity level"),
    team: str | None = Query(None, description="Filter by team/role"),
    _user: User = Depends(require_role("analyst")),
    db: AsyncSession = Depends(get_db),
) -> WorkloadAnalyticsResponse:
    """Get enhanced workload analytics for all active analysts.

    Returns per-analyst metrics including:
    * Current load (open + investigating)
    * Severity breakdown (heatmap data)
    * Average resolution time
    * SLA risk distribution
    * Risk classification (overloaded / normal / idle)

    Supports optional filtering by ``severity`` and ``team`` (role).
    """
    service = WorkloadAnalyticsService()
    items_data = await service.get_workload_analytics(
        db,
        severity_filter=severity,
        team_filter=team,
    )

    items = [AnalystAnalyticsItem(**w) for w in items_data]
    overloaded_count = sum(1 for i in items if i.is_overloaded)
    idle_count = sum(1 for i in items if i.is_idle)

    return WorkloadAnalyticsResponse(
        items=items,
        total=len(items),
        overloaded_count=overloaded_count,
        idle_count=idle_count,
        overload_threshold=service.overload_threshold,
    )
