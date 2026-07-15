import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict
from sqlalchemy.orm import Session
from src.models import OutboxEvent

logger = logging.getLogger("approval_service.events")

def emit_event(db: Session, event_type: str, data: Dict[str, Any]) -> OutboxEvent:
    """
    Saves an event to the outbox table within the current database transaction.
    This guarantees Atomicity (Transactional Outbox Pattern).
    We also log the event to show integration readiness.
    """
    event_id = str(uuid.uuid4())
    event_payload = {
        "eventId": event_id,
        "eventType": event_type,
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "data": data
    }
    
    payload_str = json.dumps(event_payload)
    
    # Save to Outbox DB Table
    db_event = OutboxEvent(
        event_type=event_type,
        payload=payload_str,
        processed=False
    )
    db.add(db_event)
    
    # Log the event (PrivacyFilter will automatically protect against any leaks)
    logger.info(f"Published Event [{event_type}]: {payload_str}")
    
    return db_event
