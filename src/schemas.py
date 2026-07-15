from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

class SourceType(str, Enum):
    PUBLICATION = "publication"
    SCENARIO = "scenario"
    EDIT = "edit"
    EXTERNAL = "external"

class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"

class BaseSchema(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )

class ApprovalRequestCreate(BaseSchema):
    source_type: SourceType
    source_id: str = Field(..., min_length=1, max_length=50)
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=1000)
    reviewer_user_ids: List[str] = Field(..., min_length=1)

    @field_validator("reviewer_user_ids")
    @classmethod
    def validate_reviewers(cls, v: List[str]) -> List[str]:
        # Filter empty values and remove duplicates while preserving order
        unique_reviewers = []
        for user_id in v:
            stripped = user_id.strip()
            if not stripped:
                raise ValueError("Reviewer user ID cannot be empty")
            if stripped not in unique_reviewers:
                unique_reviewers.append(stripped)
        if not unique_reviewers:
            raise ValueError("Must provide at least one reviewer")
        return unique_reviewers

class ApproveRequest(BaseSchema):
    comment: str = Field("Approved", max_length=1000)

class RejectRequest(BaseSchema):
    reason: str = Field(..., min_length=1, max_length=1000)

class CancelRequest(BaseSchema):
    reason: str = Field(..., min_length=1, max_length=1000)

class ReviewerResponse(BaseSchema):
    user_id: str

class ApprovalHistoryResponse(BaseSchema):
    user_id: str
    action: str
    from_status: Optional[str] = None
    to_status: str
    details: Optional[str] = None
    created_at: datetime

class ApprovalRequestResponse(BaseSchema):
    id: str
    workspace_id: str
    source_type: SourceType
    source_id: str
    title: str
    description: Optional[str] = None
    status: ApprovalStatus
    created_by: str
    created_at: datetime
    updated_at: datetime
    comment: Optional[str] = None
    reason: Optional[str] = None
    decided_by: Optional[str] = None
    decided_at: Optional[datetime] = None
    reviewer_user_ids: List[str] = Field([], validation_alias="reviewer_user_ids")
    history: List[ApprovalHistoryResponse] = []

    # Custom serializer to convert reviewers list to direct list of string IDs
    @classmethod
    def from_orm_model(cls, obj) -> "ApprovalRequestResponse":
        # Extracts reviewer user ids and matches schema
        history_list = [
            ApprovalHistoryResponse(
                user_id=h.user_id,
                action=h.action,
                from_status=h.from_status,
                to_status=h.to_status,
                details=h.details,
                created_at=h.created_at
            ) for h in obj.history
        ]
        
        # Sort history by created_at ascending
        history_list.sort(key=lambda x: x.created_at)

        return cls(
            id=obj.id,
            workspace_id=obj.workspace_id,
            source_type=obj.source_type,
            source_id=obj.source_id,
            title=obj.title,
            description=obj.description,
            status=obj.status,
            created_by=obj.created_by,
            created_at=obj.created_at,
            updated_at=obj.updated_at,
            comment=obj.comment,
            reason=obj.reason,
            decided_by=obj.decided_by,
            decided_at=obj.decided_at,
            reviewer_user_ids=[r.user_id for r in obj.reviewers],
            history=history_list
        )
