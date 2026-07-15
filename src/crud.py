from datetime import datetime
from typing import List, Optional

from fastapi import status
from sqlalchemy.orm import Session, selectinload

from src.events import emit_event
from src.models import ApprovalHistory, ApprovalRequest, Reviewer
from src.schemas import (
    ApprovalRequestCreate,
    ApproveRequest,
    CancelRequest,
    RejectRequest,
)

FINAL_STATUSES = frozenset({"approved", "rejected", "cancelled"})


class ApprovalError(Exception):
    """Business-rule error mapped to an HTTP response."""

    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _assert_not_final(request: ApprovalRequest, action: str) -> None:
    if request.status in FINAL_STATUSES:
        raise ApprovalError(
            f"Cannot {action} request in final state: '{request.status}'",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


def _reviewer_ids(request: ApprovalRequest) -> List[str]:
    return [r.user_id for r in request.reviewers]


def get_approval_request_by_id(db: Session, request_id: str) -> Optional[ApprovalRequest]:
    return (
        db.query(ApprovalRequest)
        .options(
            selectinload(ApprovalRequest.reviewers),
            selectinload(ApprovalRequest.history),
        )
        .filter(ApprovalRequest.id == request_id)
        .first()
    )


def get_approval_requests_by_workspace(db: Session, workspace_id: str) -> List[ApprovalRequest]:
    return (
        db.query(ApprovalRequest)
        .options(
            selectinload(ApprovalRequest.reviewers),
            selectinload(ApprovalRequest.history),
        )
        .filter(ApprovalRequest.workspace_id == workspace_id)
        .order_by(ApprovalRequest.created_at.desc())
        .all()
    )


def create_approval_request(
    db: Session,
    workspace_id: str,
    request_in: ApprovalRequestCreate,
    user_id: str,
) -> ApprovalRequest:
    source_type = request_in.source_type.value

    existing_pending = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.workspace_id == workspace_id,
            ApprovalRequest.source_type == source_type,
            ApprovalRequest.source_id == request_in.source_id,
            ApprovalRequest.status == "pending",
        )
        .first()
    )
    if existing_pending:
        raise ApprovalError(
            f"An active (pending) approval request already exists for {source_type} '{request_in.source_id}'",
            status_code=status.HTTP_409_CONFLICT,
        )

    db_request = ApprovalRequest(
        workspace_id=workspace_id,
        source_type=source_type,
        source_id=request_in.source_id,
        title=request_in.title,
        description=request_in.description,
        status="pending",
        created_by=user_id,
    )
    db.add(db_request)
    db.flush()

    for reviewer_id in request_in.reviewer_user_ids:
        db.add(Reviewer(request_id=db_request.id, user_id=reviewer_id))

    db.add(
        ApprovalHistory(
            request_id=db_request.id,
            user_id=user_id,
            action="create",
            from_status=None,
            to_status="pending",
            details="Approval request submitted",
        )
    )

    emit_event(
        db=db,
        event_type="approval_request.created",
        data={
            "requestId": db_request.id,
            "workspaceId": workspace_id,
            "sourceType": source_type,
            "sourceId": db_request.source_id,
            "status": db_request.status,
            "createdBy": user_id,
            "reviewerUserIds": request_in.reviewer_user_ids,
        },
    )

    db.commit()
    db.refresh(db_request)
    return get_approval_request_by_id(db, db_request.id) or db_request


def _apply_decision(
    db: Session,
    request: ApprovalRequest,
    *,
    user_id: str,
    action: str,
    new_status: str,
    details: str,
    event_type: str,
    event_extra: dict,
    set_comment: Optional[str] = None,
    set_reason: Optional[str] = None,
) -> ApprovalRequest:
    _assert_not_final(request, action)

    old_status = request.status
    request.status = new_status
    request.decided_by = user_id
    request.decided_at = datetime.utcnow()
    if set_comment is not None:
        request.comment = set_comment
    if set_reason is not None:
        request.reason = set_reason

    db.add(
        ApprovalHistory(
            request_id=request.id,
            user_id=user_id,
            action=action,
            from_status=old_status,
            to_status=new_status,
            details=details,
        )
    )

    emit_event(
        db=db,
        event_type=event_type,
        data={
            "requestId": request.id,
            "workspaceId": request.workspace_id,
            "sourceType": request.source_type,
            "sourceId": request.source_id,
            "status": new_status,
            "decidedBy": user_id,
            **event_extra,
        },
    )

    db.commit()
    db.refresh(request)
    return get_approval_request_by_id(db, request.id) or request


def approve_approval_request(
    db: Session,
    request: ApprovalRequest,
    user_id: str,
    approve_in: ApproveRequest,
) -> ApprovalRequest:
    if user_id not in _reviewer_ids(request):
        raise ApprovalError(
            "User is not a designated reviewer for this request",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    return _apply_decision(
        db,
        request,
        user_id=user_id,
        action="approve",
        new_status="approved",
        details=approve_in.comment,
        event_type="approval_request.approved",
        event_extra={"comment": approve_in.comment},
        set_comment=approve_in.comment,
    )


def reject_approval_request(
    db: Session,
    request: ApprovalRequest,
    user_id: str,
    reject_in: RejectRequest,
) -> ApprovalRequest:
    if user_id not in _reviewer_ids(request):
        raise ApprovalError(
            "User is not a designated reviewer for this request",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    return _apply_decision(
        db,
        request,
        user_id=user_id,
        action="reject",
        new_status="rejected",
        details=reject_in.reason,
        event_type="approval_request.rejected",
        event_extra={"reason": reject_in.reason},
        set_reason=reject_in.reason,
    )


def cancel_approval_request(
    db: Session,
    request: ApprovalRequest,
    user_id: str,
    cancel_in: CancelRequest,
) -> ApprovalRequest:
    if user_id != request.created_by and user_id not in _reviewer_ids(request):
        raise ApprovalError(
            "Only the creator or a designated reviewer can cancel this request",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    return _apply_decision(
        db,
        request,
        user_id=user_id,
        action="cancel",
        new_status="cancelled",
        details=cancel_in.reason,
        event_type="approval_request.cancelled",
        event_extra={"reason": cancel_in.reason},
        set_reason=cancel_in.reason,
    )
