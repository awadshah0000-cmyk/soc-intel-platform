"""Comment CRUD API — threaded comments on incidents.

Routes:
* ``POST /incidents/{incident_id}/comments`` — create a comment
* ``GET /incidents/{incident_id}/comments`` — list comments
* ``PATCH /comments/{comment_id}`` — update a comment
* ``DELETE /comments/{comment_id}`` — soft-delete a comment
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from db.session import get_db
from models.user import User
from schemas.comment import CommentCreate, CommentListResponse, CommentResponse, CommentUpdate
from services.auth import get_current_user
from services.audit.service import get_audit_service, AuditService
from services.comments import CommentService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/routes", tags=["comments"])


def _get_comment_service(audit: AuditService = Depends(get_audit_service)) -> CommentService:
    """FastAPI dependency for CommentService."""
    return CommentService(audit_service=audit)


@router.post(
    "/incidents/{incident_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_comment(
    request: Request,
    incident_id: str,
    payload: CommentCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    comment_service: CommentService = Depends(_get_comment_service),
) -> CommentResponse:
    """Create a new comment on an incident.

    Supports threaded replies via ``parent_comment_id``.
    """
    try:
        response = await comment_service.create_comment(
            db,
            incident_id=incident_id,
            author=current_user,
            payload=payload,
        )
        await db.commit()
        return response
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.get(
    "/incidents/{incident_id}/comments",
    response_model=CommentListResponse,
)
async def list_comments(
    request: Request,
    incident_id: str,
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    comment_service: CommentService = Depends(_get_comment_service),
) -> CommentListResponse:
    """List non-deleted comments for an incident, newest first."""
    try:
        items, total = await comment_service.list_comments(
            db,
            incident_id=incident_id,
            limit=limit,
            offset=offset,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    return CommentListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.patch(
    "/comments/{comment_id}",
    response_model=CommentResponse,
)
async def update_comment(
    request: Request,
    comment_id: str,
    payload: CommentUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    comment_service: CommentService = Depends(_get_comment_service),
) -> CommentResponse:
    """Update a comment's content.

    Only the author or an admin may edit.
    """
    try:
        response = await comment_service.update_comment(
            db,
            comment_id=comment_id,
            current_user=current_user,
            payload=payload,
        )
        await db.commit()
        return response
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except PermissionError as e:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(e),
        )


@router.delete(
    "/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
async def delete_comment(
    request: Request,
    comment_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    comment_service: CommentService = Depends(_get_comment_service),
) -> None:
    """Soft-delete a comment.

    Only the author or an admin may delete.
    """
    try:
        await comment_service.delete_comment(
            db,
            comment_id=comment_id,
            current_user=current_user,
        )
        await db.commit()
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except PermissionError as e:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(e),
        )
