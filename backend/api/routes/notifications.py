"""Notification API — in-app user notifications.

Routes:
* ``GET /notifications`` — list notifications for the current user
* ``PATCH /notifications/{id}/read`` — mark a single notification as read
* ``PATCH /notifications/read-all`` — mark all notifications as read for the current user
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from schemas.notification import (
    NotificationListResponse,
    NotificationResponse,
    UnreadCountResponse,
)
from services.auth import get_current_user
from services.audit.service import get_audit_service, AuditService
from services.notifications import NotificationService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["notifications"])


def _get_notification_service(
    audit: AuditService = Depends(get_audit_service),
) -> NotificationService:
    """FastAPI dependency for NotificationService with audit."""
    return NotificationService(audit_service=audit)


@router.get(
    "/notifications",
    response_model=NotificationListResponse,
)
async def list_notifications(
    request: Request,
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    unread_only: bool = Query(False, description="Filter to unread only"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    notification_service: NotificationService = Depends(_get_notification_service),
) -> NotificationListResponse:
    """List notifications for the current user, newest first."""
    items, total, unread_count = await notification_service.list_notifications(
        db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
        unread_only=unread_only,
    )

    return NotificationListResponse(
        items=items,
        total=total,
        unread_count=unread_count,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/notifications/unread-count",
    response_model=UnreadCountResponse,
)
async def get_unread_count(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    notification_service: NotificationService = Depends(_get_notification_service),
) -> UnreadCountResponse:
    """Get the count of unread notifications for the current user."""
    count = await notification_service.get_unread_count(
        db,
        user_id=current_user.id,
    )
    return UnreadCountResponse(count=count)


@router.patch(
    "/notifications/{notification_id}/read",
    response_model=NotificationResponse,
)
async def mark_notification_read(
    request: Request,
    notification_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    audit: AuditService = Depends(get_audit_service),
    notification_service: NotificationService = Depends(_get_notification_service),
) -> NotificationResponse:
    """Mark a single notification as read."""
    result = await notification_service.mark_read(
        db,
        notification_id=notification_id,
        user_id=current_user.id,
    )

    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification {notification_id} not found",
        )

    # ── Audit log ────────────────────────────────────────────────────
    try:
        await audit.log(
            db,
            action="notification.read",
            target_type="notification",
            target_id=notification_id,
            actor_id=current_user.id,
            actor_email=current_user.email,
            success=True,
        )
    except Exception:
        logger.exception("Failed to log audit for notification.read")

    return result


@router.patch(
    "/notifications/read-all",
    status_code=status.HTTP_200_OK,
)
async def mark_all_notifications_read(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    audit: AuditService = Depends(get_audit_service),
    notification_service: NotificationService = Depends(_get_notification_service),
) -> dict:
    """Mark all notifications as read for the current user."""
    updated = await notification_service.mark_all_read(
        db,
        user_id=current_user.id,
    )

    # ── Audit log ────────────────────────────────────────────────────
    try:
        await audit.log(
            db,
            action="notification.read-all",
            target_type="notification",
            actor_id=current_user.id,
            actor_email=current_user.email,
            new_value={"count": updated},
            success=True,
        )
    except Exception:
        logger.exception("Failed to log audit for notification.read-all")

    return {"updated": updated}
