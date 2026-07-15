import json
import logging
from typing import Any, Dict, Optional
from fastapi import Header, HTTPException, Request, status, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from src.database import get_db
from src.models import IdempotencyKey

logger = logging.getLogger("approval_service.idempotency")

class IdempotencyHitException(Exception):
    """Exception raised when an idempotency key is matched."""
    def __init__(self, status_code: int, body: Dict[str, Any]):
        self.status_code = status_code
        self.body = body


def get_idempotency_key(
    request: Request,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key")
) -> Optional[str]:
    """Extracts the Idempotency-Key from headers for POST requests."""
    if request.method == "POST" and idempotency_key:
        return idempotency_key.strip()
    return None


def verify_idempotency(
    db: Session,
    key: Optional[str],
    workspace_id: str
) -> None:
    """
    Checks if the idempotency key already exists.
    If it exists, raises an IdempotencyHitException to immediately short-circuit 
    the request and return the cached response.
    """
    if not key:
        return

    # Check database
    record = db.query(IdempotencyKey).filter(IdempotencyKey.key == key).first()
    if record:
        # Extra safety: Ensure the workspace matches
        if record.workspace_id != workspace_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency Key workspace mismatch"
            )
        
        try:
            body = json.loads(record.response_body)
            logger.info(f"Idempotency HIT for key '{key}'")
            raise IdempotencyHitException(status_code=record.response_code, body=body)
        except json.JSONDecodeError:
            logger.error(f"Failed to decode cached response for key '{key}'")
            # If the database contains corrupted JSON, let's treat it as a miss and continue


def save_idempotency_response(
    db: Session,
    key: Optional[str],
    workspace_id: str,
    response_code: int,
    response_data: Dict[str, Any]
) -> None:
    """Saves a successful API response to the database for future replays."""
    if not key:
        return

    try:
        # Check if already exists to prevent duplicate insertion error
        existing = db.query(IdempotencyKey).filter(IdempotencyKey.key == key).first()
        if existing:
            return

        serialized_body = json.dumps(response_data)
        record = IdempotencyKey(
            key=key,
            workspace_id=workspace_id,
            response_code=response_code,
            response_body=serialized_body
        )
        db.add(record)
        db.commit()
        logger.info(f"Idempotency response saved for key '{key}'")
    except Exception as e:
        logger.error(f"Failed to save idempotency record: {str(e)}")
        # Don't fail the request if saving the idempotency record fails, but log it
