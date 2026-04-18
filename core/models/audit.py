"""
Audit logging models.

Defines audit event structure and logging schemas for
tracking all connector operations and API access.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, ConfigDict


class AuditAction(str, Enum):
    """Types of auditable actions."""
    
    # Connector lifecycle
    CONNECTOR_CREATE = "connector.create"
    CONNECTOR_UPDATE = "connector.update"
    CONNECTOR_DELETE = "connector.delete"
    CONNECTOR_CONNECT = "connector.connect"
    CONNECTOR_DISCONNECT = "connector.disconnect"
    CONNECTOR_REFRESH = "connector.refresh"
    
    # Connector operations
    CONNECTOR_READ = "connector.read"
    CONNECTOR_WRITE = "connector.write"
    CONNECTOR_MODIFY = "connector.modify"
    CONNECTOR_DELETE_RESOURCE = "connector.delete_resource"
    
    # Authentication
    AUTH_LOGIN = "auth.login"
    AUTH_LOGOUT = "auth.logout"
    AUTH_TOKEN_REFRESH = "auth.token_refresh"
    AUTH_TOKEN_REVOKE = "auth.token_revoke"
    
    # Webhooks
    WEBHOOK_RECEIVE = "webhook.receive"
    WEBHOOK_PROCESS = "webhook.process"
    WEBHOOK_DELIVER = "webhook.deliver"
    WEBHOOK_FAIL = "webhook.fail"
    
    # Tenant management
    TENANT_CREATE = "tenant.create"
    TENANT_UPDATE = "tenant.update"
    TENANT_DELETE = "tenant.delete"
    
    # Admin actions
    ADMIN_CONFIG_CHANGE = "admin.config_change"
    ADMIN_RATE_LIMIT_CHANGE = "admin.rate_limit_change"


class AuditSeverity(str, Enum):
    """Audit event severity levels."""
    
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class AuditEvent(BaseModel):
    """
    Audit event structure.
    
    Records a single auditable action with full context
    including who, what, when, and from where.
    """
    
    event_id: str = Field(
        ...,
        description="Unique event identifier (UUID)",
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.utcnow(),
        description="Event timestamp",
    )
    action: AuditAction = Field(..., description="Type of action performed")
    severity: AuditSeverity = Field(
        default=AuditSeverity.INFO,
        description="Event severity level",
    )
    
    # Who
    tenant_id: str = Field(..., description="Tenant identifier")
    user_id: Optional[str] = Field(None, description="User who performed action")
    user_email: Optional[str] = Field(None, description="User email for audit trail")
    
    # What
    resource_type: str = Field(..., description="Type of resource affected")
    resource_id: Optional[str] = Field(None, description="Identifier of affected resource")
    connector_type: Optional[str] = Field(None, description="Connector type if applicable")
    
    # Details
    description: str = Field(..., description="Human-readable event description")
    request_method: Optional[str] = Field(None, description="HTTP method")
    request_path: Optional[str] = Field(None, description="API endpoint path")
    request_body: Optional[Dict[str, Any]] = Field(
        None,
        description="Request body (sensitive data redacted)",
    )
    response_status: Optional[int] = Field(None, description="HTTP response status code")
    
    # Context
    ip_address: Optional[str] = Field(None, description="Client IP address")
    user_agent: Optional[str] = Field(None, description="Client user agent")
    correlation_id: Optional[str] = Field(None, description="Request correlation ID")
    
    # Result
    success: bool = Field(..., description="Whether action succeeded")
    error_message: Optional[str] = Field(None, description="Error if failed")
    
    # Metadata
    duration_ms: Optional[int] = Field(None, description="Operation duration in ms")
    metadata: Dict[str, Any] = Field(default_factory=dict)
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "event_id": "550e8400-e29b-41d4-a716-446655440000",
                "timestamp": "2024-01-15T10:30:00Z",
                "action": "connector.read",
                "severity": "info",
                "tenant_id": "tenant_abc123",
                "user_id": "user_xyz789",
                "resource_type": "file",
                "resource_id": "file_123",
                "connector_type": "microsoft_onedrive",
                "description": "Read file from OneDrive",
                "success": True,
                "duration_ms": 245,
            }
        }
    )


class AuditLog(BaseModel):
    """Audit log entry with query capabilities."""
    
    events: List[AuditEvent] = Field(
        default_factory=list,
        description="List of audit events",
    )
    total: int = Field(..., description="Total events matching query")
    offset: int = Field(0, description="Offset in results")
    limit: int = Field(100, description="Max events returned")
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "events": [],
                "total": 0,
                "offset": 0,
                "limit": 100,
            }
        }
    )


class AuditLogQuery(BaseModel):
    """Query parameters for audit log search."""
    
    tenant_id: str
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    actions: Optional[List[AuditAction]] = None
    user_id: Optional[str] = None
    resource_type: Optional[str] = None
    resource_id: Optional[str] = None
    connector_type: Optional[str] = None
    severity: Optional[AuditSeverity] = None
    success: Optional[bool] = None
    limit: int = Field(default=100, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)


class AuditSummary(BaseModel):
    """Summary statistics for audit logs."""
    
    total_events: int = Field(..., description="Total events in period")
    by_action: Dict[str, int] = Field(..., description="Count by action type")
    by_severity: Dict[str, int] = Field(..., description="Count by severity")
    success_rate: float = Field(..., description="Percentage of successful events")
    tenant_id: str = Field(..., description="Tenant identifier")
    period_start: datetime = Field(..., description="Period start")
    period_end: datetime = Field(..., description="Period end")
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "total_events": 1523,
                "by_action": {"connector.read": 1000, "connector.write": 500},
                "by_severity": {"info": 1500, "warning": 20, "error": 3},
                "success_rate": 99.8,
                "tenant_id": "tenant_abc123",
                "period_start": "2024-01-01T00:00:00Z",
                "period_end": "2024-01-31T23:59:59Z",
            }
        }
    )


class AuditExportRequest(BaseModel):
    """Request model for exporting audit logs."""
    
    format: str = Field(default="json", pattern="^(json|csv)$")
    query: AuditLogQuery
    include_request_body: bool = Field(default=False)
    include_response_body: bool = Field(default=False)