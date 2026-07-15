import logging
from pathlib import Path as FilePath
from typing import Callable, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Path, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.auth import AuthenticatedUser, PermissionChecker
from src.crud import (
    ApprovalError,
    approve_approval_request,
    cancel_approval_request,
    create_approval_request,
    get_approval_request_by_id,
    get_approval_requests_by_workspace,
    reject_approval_request,
)
from src.database import get_db
from src.idempotency import (
    IdempotencyHitException,
    get_idempotency_key,
    save_idempotency_response,
    verify_idempotency,
)
from src.logging_config import setup_logging
from src.schemas import (
    ApprovalRequestCreate,
    ApprovalRequestResponse,
    ApproveRequest,
    CancelRequest,
    RejectRequest,
)

setup_logging()
logger = logging.getLogger("approval_service.main")

STATIC_DIR = FilePath(__file__).resolve().parent.parent / "static"

app = FastAPI(
    title="Approval Service",
    description="Content approval lifecycle service (create → decide → audit → events).",
    version="1.0.0",
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def ui_home():
    index = STATIC_DIR / "index.html"
    if not index.exists():
        raise HTTPException(status_code=404, detail="UI not found")
    return FileResponse(index)


@app.exception_handler(ApprovalError)
async def approval_error_handler(_request: Request, exc: ApprovalError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.exception_handler(IdempotencyHitException)
async def idempotency_hit_handler(_request: Request, exc: IdempotencyHitException):
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.body,
        headers={"X-Cache-Lookup": "HIT"},
    )


def _get_request_or_404(db: Session, workspace_id: str, request_id: str):
    request = get_approval_request_by_id(db, request_id)
    if not request or request.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval request not found",
        )
    return request


def _run_mutation(
    db: Session,
    *,
    workspace_id: str,
    idempotency_key: Optional[str],
    success_code: int,
    action: Callable,
    error_label: str,
):
    verify_idempotency(db, idempotency_key, workspace_id)
    try:
        db_request = action()
        response_data = ApprovalRequestResponse.from_orm_model(db_request)
        save_idempotency_response(
            db,
            idempotency_key,
            workspace_id,
            success_code,
            jsonable_encoder(response_data),
        )
        return response_data
    except IdempotencyHitException:
        raise
    except ApprovalError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("Unexpected error during %s", error_label)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred",
        )


@app.get("/health", status_code=status.HTTP_200_OK)
def health_check():
    return {"status": "ok"}


@app.get("/ready", status_code=status.HTTP_200_OK)
def readiness_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception as exc:
        logger.error("Readiness check failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection is unavailable",
        )


@app.post(
    "/api/v1/workspaces/{workspace_id}/approval-requests",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def api_create_approval_request(
    request_in: ApprovalRequestCreate,
    workspace_id: str = Path(..., description="Workspace ID"),
    user: AuthenticatedUser = Depends(PermissionChecker("approval:create")),
    idempotency_key: Optional[str] = Depends(get_idempotency_key),
    db: Session = Depends(get_db),
):
    return _run_mutation(
        db,
        workspace_id=workspace_id,
        idempotency_key=idempotency_key,
        success_code=status.HTTP_201_CREATED,
        error_label="approval request creation",
        action=lambda: create_approval_request(db, workspace_id, request_in, user.user_id),
    )


@app.get(
    "/api/v1/workspaces/{workspace_id}/approval-requests",
    response_model=List[ApprovalRequestResponse],
)
def api_list_approval_requests(
    workspace_id: str = Path(..., description="Workspace ID"),
    user: AuthenticatedUser = Depends(PermissionChecker("approval:read")),
    db: Session = Depends(get_db),
):
    requests = get_approval_requests_by_workspace(db, workspace_id)
    return [ApprovalRequestResponse.from_orm_model(item) for item in requests]


@app.get(
    "/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}",
    response_model=ApprovalRequestResponse,
)
def api_get_approval_request(
    workspace_id: str = Path(..., description="Workspace ID"),
    request_id: str = Path(..., description="Approval request ID"),
    user: AuthenticatedUser = Depends(PermissionChecker("approval:read")),
    db: Session = Depends(get_db),
):
    request = _get_request_or_404(db, workspace_id, request_id)
    return ApprovalRequestResponse.from_orm_model(request)


@app.post(
    "/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/approve",
    response_model=ApprovalRequestResponse,
)
def api_approve_approval_request(
    approve_in: ApproveRequest,
    workspace_id: str = Path(..., description="Workspace ID"),
    request_id: str = Path(..., description="Approval request ID"),
    user: AuthenticatedUser = Depends(PermissionChecker("approval:decide")),
    idempotency_key: Optional[str] = Depends(get_idempotency_key),
    db: Session = Depends(get_db),
):
    return _run_mutation(
        db,
        workspace_id=workspace_id,
        idempotency_key=idempotency_key,
        success_code=status.HTTP_200_OK,
        error_label="approve",
        action=lambda: approve_approval_request(
            db,
            _get_request_or_404(db, workspace_id, request_id),
            user.user_id,
            approve_in,
        ),
    )


@app.post(
    "/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/reject",
    response_model=ApprovalRequestResponse,
)
def api_reject_approval_request(
    reject_in: RejectRequest,
    workspace_id: str = Path(..., description="Workspace ID"),
    request_id: str = Path(..., description="Approval request ID"),
    user: AuthenticatedUser = Depends(PermissionChecker("approval:decide")),
    idempotency_key: Optional[str] = Depends(get_idempotency_key),
    db: Session = Depends(get_db),
):
    return _run_mutation(
        db,
        workspace_id=workspace_id,
        idempotency_key=idempotency_key,
        success_code=status.HTTP_200_OK,
        error_label="reject",
        action=lambda: reject_approval_request(
            db,
            _get_request_or_404(db, workspace_id, request_id),
            user.user_id,
            reject_in,
        ),
    )


@app.post(
    "/api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/cancel",
    response_model=ApprovalRequestResponse,
)
def api_cancel_approval_request(
    cancel_in: CancelRequest,
    workspace_id: str = Path(..., description="Workspace ID"),
    request_id: str = Path(..., description="Approval request ID"),
    user: AuthenticatedUser = Depends(PermissionChecker("approval:cancel")),
    idempotency_key: Optional[str] = Depends(get_idempotency_key),
    db: Session = Depends(get_db),
):
    return _run_mutation(
        db,
        workspace_id=workspace_id,
        idempotency_key=idempotency_key,
        success_code=status.HTTP_200_OK,
        error_label="cancel",
        action=lambda: cancel_approval_request(
            db,
            _get_request_or_404(db, workspace_id, request_id),
            user.user_id,
            cancel_in,
        ),
    )
