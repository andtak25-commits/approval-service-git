import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, ForeignKey, Integer, Boolean, UniqueConstraint
from sqlalchemy.orm import relationship
from src.database import Base

def generate_uuid() -> str:
    return str(uuid.uuid4())

class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    id = Column(String(50), primary_key=True, default=generate_uuid)
    workspace_id = Column(String(50), nullable=False, index=True)
    source_type = Column(String(30), nullable=False)  # e.g., publication, scenario, edit, external
    source_id = Column(String(50), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    description = Column(String(1000), nullable=True)
    status = Column(String(30), default="pending", nullable=False, index=True)  # pending, approved, rejected, cancelled
    
    created_by = Column(String(50), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    
    # Final decisions fields
    comment = Column(String(1000), nullable=True)
    reason = Column(String(1000), nullable=True)
    decided_by = Column(String(50), nullable=True)
    decided_at = Column(DateTime, nullable=True)

    # Relationships
    reviewers = relationship("Reviewer", back_populates="request", cascade="all, delete-orphan")
    history = relationship("ApprovalHistory", back_populates="request", cascade="all, delete-orphan")

    __table_args__ = (
        # A workspace cannot have multiple active (pending) requests for the exact same source
        # This prevents duplicate requests at the domain validation level.
        # However, we allow multiple requests for the same source as long as only one is active (pending).
        # We will enforce this via business logic in CRUD, as database partial unique constraints
        # can be tricky depending on sqlite/postgres differences.
    )


class Reviewer(Base):
    __tablename__ = "reviewers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    request_id = Column(String(50), ForeignKey("approval_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(50), nullable=False)

    # Relationship
    request = relationship("ApprovalRequest", back_populates="reviewers")

    __table_args__ = (
        UniqueConstraint("request_id", "user_id", name="uq_request_reviewer"),
    )


class ApprovalHistory(Base):
    __tablename__ = "approval_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    request_id = Column(String(50), ForeignKey("approval_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(50), nullable=False)  # User who performed the action
    action = Column(String(30), nullable=False)    # create, approve, reject, cancel
    from_status = Column(String(30), nullable=True)
    to_status = Column(String(30), nullable=False)
    details = Column(String(1000), nullable=True)  # Store comment, reason, etc.
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Relationship
    request = relationship("ApprovalRequest", back_populates="history")


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    key = Column(String(255), primary_key=True)
    workspace_id = Column(String(50), nullable=False)
    response_code = Column(Integer, nullable=False)
    response_body = Column(String, nullable=False)  # JSON serialized string
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_type = Column(String(50), nullable=False)
    payload = Column(String, nullable=False)  # JSON serialized dict
    processed = Column(Boolean, default=False, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
