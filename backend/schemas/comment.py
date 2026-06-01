"""Pydantic schemas for Comment requests and responses."""

from datetime import datetime

from pydantic import BaseModel, Field


class CommentCreate(BaseModel):
    """Payload for creating a comment on an incident."""

    content: str = Field(..., min_length=1, max_length=10000, description="Comment body text")
    parent_comment_id: str | None = Field(
        None, description="ID of the parent comment for threaded replies"
    )


class CommentUpdate(BaseModel):
    """Payload for updating an existing comment."""

    content: str = Field(..., min_length=1, max_length=10000, description="Updated comment body text")


class CommentResponse(BaseModel):
    """Public representation of a comment."""

    id: str
    incident_id: str
    author_id: str
    author_display_name: str | None = None
    content: str
    parent_comment_id: str | None = None
    is_deleted: bool = False
    reply_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CommentListResponse(BaseModel):
    """Paginated list of comments for an incident."""

    items: list[CommentResponse]
    total: int
    limit: int
    offset: int
