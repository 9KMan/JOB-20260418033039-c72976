"""
SQLAlchemy ORM models for the connector framework.

Defines database schema for connectors, tenants, and audit logs.
"""

import uuid
from datetime import datetime
from typing import Dict, List, Optional

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
    Index,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship

Base = declarative_base()


def generate_uuid() -> str:
    """Generate a new UUID string."""
    return str(uuid.uuid4())


class TenantModel(Base):
    """Tenant organization model."""
    
    __tablename__ = "tenants"
    
    id = Column(String(50), primary_key=True, default=generate_uuid)
    name = Column(String(255), nullable=False)
    plan = Column(String(50), default="free")
    max_connectors = Column(Integer, default=5)
    rate_limit_multiplier = Column(Float, default=1.0)
    is_active = Column(Boolean, default=True)
    metadata = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    connectors = relationship("ConnectorModel", back_populates="tenant", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLogModel", back_populates="tenant", cascade="all, delete-orphan")
    
    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "plan": self.plan,
            "max_connectors": self.max_connectors,
            "rate_limit_multiplier": self.rate_limit_multiplier,
            "is_active": self.is_active,
            "metadata": self.metadata,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ConnectorModel(Base):
    """Connector registration model."""
    
    __tablename__ = "connectors"
    
    id = Column(String(50), primary_key=True, default=generate_uuid)
    tenant_id = Column(String(50), ForeignKey("tenants.id"), nullable=False, index=True)
    connector_type = Column(String(50), nullable=False)
    name = Column(String(255), nullable=False)
    status = Column(String(20), default="pending")
    capabilities = Column(JSON, default=list)
    credentials_encrypted = Column(Text)  # Encrypted OAuth tokens
    config = Column(JSON, default=dict)
    error_message = Column(Text, nullable=True)
    last_heartbeat = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    tenant = relationship("TenantModel", back_populates="connectors")
    
    # Indexes
    __table_args__ = (
        Index("ix_connectors_tenant_type", "tenant_id", "connector_type"),
        Index("ix_connectors_status", "status"),
    )
    
    def to_dict(self) -> Dict:
        """Convert to dictionary (credentials excluded)."""
        return {
            "id": self.id,
            "tenant_id": self.tenant_id,
            "connector_type": self.connector_type,
            "name": self.name,
            "status": self.status,
            "capabilities": self.capabilities,
            "config": self.config,
            "error_message": self.error_message,
            "last_heartbeat": self.last_heartbeat.isoformat() if self.last_heartbeat else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
    
    def to_response_dict(self) -> Dict:
        """Convert to API response dictionary."""
        return {
            "id": self.id,
            "connector_type": self.connector_type,
            "name": self.name,
            "status": self.status,
            "tenant_id": self.tenant_id,
            "capabilities": self.capabilities,
            "config": self.config,
            "error_message": self.error_message,
            "last_heartbeat": self.last_heartbeat,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class AuditLogModel(Base):
    """Audit log entry model."""
    
    __tablename__ = "audit_logs"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(String(50), ForeignKey("tenants.id"), nullable=False, index=True)
    user_id = Column(String(50), nullable=True)
    action = Column(String(50), nullable=False, index=True)
    severity = Column(String(20), default="info")
    resource_type = Column(String(50), nullable=True)
    resource_id = Column(String(100), nullable=True)
    connector_type = Column(String(50), nullable=True)
    description = Column(Text)
    request_method = Column(String(10), nullable=True)
    request_path = Column(String(255), nullable=True)
    request_body = Column(JSON, nullable=True)
    response_status = Column(Integer, nullable=True)
    ip_address = Column(String(50), nullable=True)
    user_agent = Column(Text, nullable=True)
    correlation_id = Column(String(50), nullable=True, index=True)
    success = Column(Boolean, default=True)
    error_message = Column(Text, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    metadata = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    
    # Relationships
    tenant = relationship("TenantModel", back_populates="audit_logs")
    
    # Indexes
    __table_args__ = (
        Index("ix_audit_logs_tenant_action", "tenant_id", "action"),
        Index("ix_audit_logs_tenant_created", "tenant_id", "created_at"),
        Index("ix_audit_logs_resource", "resource_type", "resource_id"),
    )
    
    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "tenant_id": self.tenant_id,
            "user_id": self.user_id,
            "action": self.action,
            "severity": self.severity,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "connector_type": self.connector_type,
            "description": self.description,
            "request_method": self.request_method,
            "request_path": self.request_path,
            "request_body": self.request_body,
            "response_status": self.response_status,
            "ip_address": self.ip_address,
            "user_agent": self.user_agent,
            "correlation_id": self.correlation_id,
            "success": self.success,
            "error_message": self.error_message,
            "duration_ms": self.duration_ms,
            "metadata": self.metadata,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class WebhookDeliveryModel(Base):
    """Webhook delivery tracking model."""
    
    __tablename__ = "webhook_deliveries"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(String(50), ForeignKey("tenants.id"), nullable=False, index=True)
    source = Column(String(50), nullable=False)  # microsoft, google, slack, etc.
    event_type = Column(String(100), nullable=False)
    event_id = Column(String(255), nullable=True)
    payload = Column(JSON, nullable=False)
    headers = Column(JSON, nullable=True)
    status = Column(String(20), default="pending")  # pending, delivered, failed, retrying
    attempts = Column(Integer, default=0)
    last_attempt = Column(DateTime, nullable=True)
    next_retry = Column(DateTime, nullable=True)
    response_status = Column(Integer, nullable=True)
    response_body = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    
    # Indexes
    __table_args__ = (
        Index("ix_webhook_deliveries_tenant_source", "tenant_id", "source"),
        Index("ix_webhook_deliveries_status_next", "status", "next_retry"),
    )
    
    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "tenant_id": self.tenant_id,
            "source": self.source,
            "event_type": self.event_type,
            "event_id": self.event_id,
            "payload": self.payload,
            "status": self.status,
            "attempts": self.attempts,
            "last_attempt": self.last_attempt.isoformat() if self.last_attempt else None,
            "next_retry": self.next_retry.isoformat() if self.next_retry else None,
            "response_status": self.response_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class RateLimitRecordModel(Base):
    """Rate limit tracking per tenant/connector."""
    
    __tablename__ = "rate_limit_records"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(String(50), nullable=False, index=True)
    connector_id = Column(String(50), nullable=True, index=True)
    resource = Column(String(100), nullable=False)  # API endpoint pattern
    requests_count = Column(Integer, default=0)
    window_start = Column(DateTime, nullable=False)
    window_end = Column(DateTime, nullable=False)
    limit = Column(Integer, nullable=False)
    remaining = Column(Integer, nullable=False)
    reset_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Indexes
    __table_args__ = (
        Index("ix_rate_limit_tenant_resource", "tenant_id", "resource"),
        Index("ix_rate_limit_window", "window_start", "window_end"),
    )