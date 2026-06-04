"""SOAR Action API — manage configurable webhook actions.

Provides full CRUD for SOAR actions plus test execution and log inspection.

Routes:
* ``GET /soar/actions`` — list configured actions
* ``POST /soar/actions`` — create a new action
* ``GET /soar/actions/{id}`` — get action details
* ``PATCH /soar/actions/{id}`` — update an action
* ``DELETE /soar/actions/{id}`` — soft-delete (deactivate) an action
* ``POST /soar/actions/{id}/test`` — fire a test payload
* ``GET /soar/actions/{id}/logs`` — view execution history
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select, func as sa_func
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from db.session import get_db
from models.soar_action import SOARAction, SOARActionLog
from models.user import User
from schemas.soar import (
    SOARActionCreate,
    SOARActionListResponse,
    SOARActionLogListResponse,
    SOARActionLogResponse,
    SOARActionResponse,
    SOARActionTestResult,
    SOARActionUpdate,
)
from services.auth import get_current_user, require_role
from services.audit.service import AuditService, get_audit_service
from services.soar.dispatcher import SOARActionDispatcher
from services.websocket.manager import manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes/soar", tags=["soar"])


# ── List ──────────────────────────────────────────────────────────────


@router.get("/actions", response_model=SOARActionListResponse)
async def list_soar_actions(
    trigger_event: str | None = Query(
        None, description="Filter by trigger event"
    ),
    active_only: bool = Query(
        False, description="Only return active actions"
    ),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> SOARActionListResponse:
    """List all configured SOAR actions.

    Supports optional filtering by trigger event and active status.
    """
    stmt = select(SOARAction).order_by(SOARAction.created_at.desc())

    if trigger_event:
        stmt = stmt.where(SOARAction.trigger_event == trigger_event)
    if active_only:
        stmt = stmt.where(SOARAction.is_active.is_(True))

    result = await db.execute(stmt)
    actions = list(result.scalars().all())

    return SOARActionListResponse(
        items=[SOARActionResponse.model_validate(a) for a in actions],
        total=len(actions),
    )


# ── Create ────────────────────────────────────────────────────────────


@router.post(
    "/actions",
    response_model=SOARActionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_soar_action(
    request: Request,
    payload: SOARActionCreate,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("admin")),
    audit: AuditService = Depends(get_audit_service),
) -> SOARActionResponse:
    """Create a new SOAR webhook action.

    Requires ``admin`` role.
    The ``headers`` field may contain environment variable references
    using the format ``{{ env.VARIABLE_NAME }}`` for sensitive values.
    """
    # Check for duplicate name
    existing_stmt = select(SOARAction).where(SOARAction.name == payload.name)
    existing_result = await db.execute(existing_stmt)
    if existing_result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"SOAR action with name '{payload.name}' already exists",
        )

    action = SOARAction(
        name=payload.name,
        description=payload.description,
        trigger_event=payload.trigger_event,
        webhook_url=payload.webhook_url,
        http_method=payload.http_method,
        headers=payload.headers,
        template=payload.template,
        max_retries=payload.max_retries,
        retry_delay_seconds=payload.retry_delay_seconds,
        timeout_seconds=payload.timeout_seconds,
        is_active=payload.is_active,
    )
    db.add(action)
    await db.flush()
    await db.refresh(action)

    # ── Audit trail ─────────────────────────────────────────────────
    await audit.log(
        db,
        action="soar.action.created",
        target_type="soar_action",
        target_id=action.id,
        new_value=payload.model_dump(exclude={"headers"}),
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    await db.commit()

    # ── WebSocket broadcast ──────────────────────────────────────────
    try:
        await manager.broadcast({
            "event": "soar.action.created",
            "action_id": action.id,
            "name": action.name,
            "trigger_event": action.trigger_event,
        })
    except Exception:
        logger.exception("WebSocket broadcast failed for soar.action.created")

    logger.info(
        "SOAR action created: name=%s trigger=%s url=%s",
        action.name, action.trigger_event, action.webhook_url,
    )

    return SOARActionResponse.model_validate(action)


# ── Get ────────────────────────────────────────────────────────────────


@router.get("/actions/{action_id}", response_model=SOARActionResponse)
async def get_soar_action(
    action_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> SOARActionResponse:
    """Get details of a specific SOAR action."""
    stmt = select(SOARAction).where(SOARAction.id == action_id)
    result = await db.execute(stmt)
    action = result.scalar_one_or_none()

    if not action:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SOAR action {action_id} not found",
        )

    return SOARActionResponse.model_validate(action)


# ── Update ─────────────────────────────────────────────────────────────


@router.patch("/actions/{action_id}", response_model=SOARActionResponse)
async def update_soar_action(
    request: Request,
    action_id: str,
    payload: SOARActionUpdate,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("admin")),
    audit: AuditService = Depends(get_audit_service),
) -> SOARActionResponse:
    """Update an existing SOAR action.

    Requires ``admin`` role.
    Only provided fields are updated (partial update).
    """
    stmt = select(SOARAction).where(SOARAction.id == action_id)
    result = await db.execute(stmt)
    action = result.scalar_one_or_none()

    if not action:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SOAR action {action_id} not found",
        )

    # If name is being changed, check for duplicates
    if payload.name is not None and payload.name != action.name:
        dup_stmt = select(SOARAction).where(
            SOARAction.name == payload.name,
            SOARAction.id != action_id,
        )
        dup_result = await db.execute(dup_stmt)
        if dup_result.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"SOAR action with name '{payload.name}' already exists",
            )

    # Capture old values for audit (exclude headers to prevent secret leakage)
    old_values = {
        "name": action.name,
        "trigger_event": action.trigger_event,
        "webhook_url": action.webhook_url,
        "http_method": action.http_method,
        "is_active": action.is_active,
        "description": action.description,
    }

    # Use exclude_unset to distinguish between "not provided" and "explicitly None"
    update_data = payload.model_dump(exclude_unset=True)

    if "name" in update_data:
        action.name = payload.name
    if "description" in update_data:
        action.description = payload.description
    if "trigger_event" in update_data:
        action.trigger_event = payload.trigger_event
    if "webhook_url" in update_data:
        action.webhook_url = payload.webhook_url
    if "http_method" in update_data:
        action.http_method = payload.http_method
    if "headers" in update_data:
        action.headers = payload.headers
    if "template" in update_data:
        action.template = payload.template
    if "max_retries" in update_data:
        action.max_retries = payload.max_retries
    if "retry_delay_seconds" in update_data:
        action.retry_delay_seconds = payload.retry_delay_seconds
    if "timeout_seconds" in update_data:
        action.timeout_seconds = payload.timeout_seconds
    if "is_active" in update_data:
        action.is_active = payload.is_active

    await db.flush()
    await db.refresh(action)

    # ── Audit trail (headers excluded to prevent secret leakage) ────
    audit_old = {k: v for k, v in old_values.items() if k != "headers"}
    audit_new = {k: v for k, v in update_data.items() if k != "headers"}
    await audit.log(
        db,
        action="soar.action.updated",
        target_type="soar_action",
        target_id=action.id,
        old_value=audit_old,
        new_value=audit_new,
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    await db.commit()

    # ── WebSocket broadcast ──────────────────────────────────────────
    try:
        await manager.broadcast({
            "event": "soar.action.updated",
            "action_id": action.id,
            "name": action.name,
        })
    except Exception:
        logger.exception("WebSocket broadcast failed for soar.action.updated")

    return SOARActionResponse.model_validate(action)


# ── Delete (deactivate) ───────────────────────────────────────────────


@router.delete(
    "/actions/{action_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
async def delete_soar_action(
    request: Request,
    action_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("admin")),
    audit: AuditService = Depends(get_audit_service),
) -> None:
    """Soft-delete (deactivate) a SOAR action.

    Requires ``admin`` role.
    The action is deactivated rather than deleted to preserve log history.
    """
    stmt = select(SOARAction).where(SOARAction.id == action_id)
    result = await db.execute(stmt)
    action = result.scalar_one_or_none()

    if not action:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SOAR action {action_id} not found",
        )

    old_is_active = action.is_active
    action.is_active = False
    await db.flush()

    # ── Audit trail ─────────────────────────────────────────────────
    await audit.log(
        db,
        action="soar.action.deactivated",
        target_type="soar_action",
        target_id=action.id,
        old_value={"is_active": old_is_active},
        new_value={"is_active": False},
        actor_id=_user.id,
        actor_email=_user.email,
        success=True,
    )

    await db.commit()

    # ── WebSocket broadcast ──────────────────────────────────────────
    try:
        await manager.broadcast({
            "event": "soar.action.deactivated",
            "action_id": action.id,
            "name": action.name,
        })
    except Exception:
        logger.exception("WebSocket broadcast failed for soar.action.deactivated")


# ── Test execution ────────────────────────────────────────────────────


@router.post(
    "/actions/{action_id}/test",
    response_model=SOARActionTestResult,
)
async def test_soar_action(
    action_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_role("analyst")),
) -> SOARActionTestResult:
    """Execute a test dispatch for a SOAR action.

    Sends a real HTTP request to the configured webhook URL with
    dummy values for all template variables. Results are not logged
    to the action log — this is a dry-run for verification purposes.
    """
    stmt = select(SOARAction).where(SOARAction.id == action_id)
    result = await db.execute(stmt)
    action = result.scalar_one_or_none()

    if not action:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SOAR action {action_id} not found",
        )

    dispatcher = SOARActionDispatcher()

    try:
        test_result = await dispatcher.test_action(action)
        return SOARActionTestResult(
            success=test_result["success"],
            response_status=test_result["response_status"],
            response_body=test_result["response_body"],
            error_message=test_result["error_message"],
            duration_ms=test_result["duration_ms"],
            request_preview=test_result["request_preview"],
        )
    except Exception as exc:
        logger.exception(
            "SOAR test execution failed for action=%s", action_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Test execution failed: {exc}",
        )


# ── View logs ─────────────────────────────────────────────────────────


@router.get(
    "/actions/{action_id}/logs",
    response_model=SOARActionLogListResponse,
)
async def list_soar_action_logs(
    action_id: str,
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> SOARActionLogListResponse:
    """View execution history for a specific SOAR action."""
    # Verify action exists
    action_stmt = select(SOARAction).where(SOARAction.id == action_id)
    action_result = await db.execute(action_stmt)
    if not action_result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SOAR action {action_id} not found",
        )

    # Count total logs
    count_stmt = select(sa_func.count(SOARActionLog.id)).where(
        SOARActionLog.action_id == action_id,
    )
    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    # Fetch page
    logs_stmt = (
        select(SOARActionLog)
        .where(SOARActionLog.action_id == action_id)
        .order_by(SOARActionLog.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    logs_result = await db.execute(logs_stmt)
    logs = list(logs_result.scalars().all())

    return SOARActionLogListResponse(
        items=[SOARActionLogResponse.model_validate(log) for log in logs],
        total=total,
        limit=limit,
        offset=offset,
    )
