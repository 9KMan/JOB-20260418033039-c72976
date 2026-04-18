"""
Multi-tenant data models.

Defines tenant context, token data, and tenant-related schemas
for multi-tenant isolation and security.
"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, ConfigDict


class TokenData(BaseModel):
    """
    JWT token payload data.
    
    Represents the claims stored in a JWT access token
    including tenant and user identification.
    """
    
    tenant_id: str = Field(..., description="Tenant identifier")
    user_id: str = Field(..., description="User identifier within tenant")
    scopes: List[str] = Field(default_factory=list, description="Permission scopes")
    exp: Optional[int] = Field(None, description="Token expiration timestamp")
    iat: Optional[int] = Field(None, description="Token issued at timestamp")
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "tenant_id": "tenant_abc123",
                "user_id": "user_xyz789",
                "scopes": ["connectors:read", "connectors:write"],
                "exp": 1705320000,
                "iat": 1705318200,
            }
        }
    )


class TenantContext(BaseModel):
    """
    Current tenant context extracted from request.
    
    This is the primary mechanism for tenant isolation in the
    connector framework. All operations use tenant_id from
    this context to scope data access.
    """
    
    tenant_id: str = Field(..., description="Current tenant identifier")
    user_id: Optional[str] = Field(None, description="Current user identifier")
    scopes: List[str] = Field(default_factory=list, description="User's permission scopes")
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "tenant_id": "tenant_abc123",
                "user_id": "user_xyz789",
                "scopes": ["connectors:read", "connectors:write", "webhooks:manage"],
            }
        }
    )
    
    def has_scope(self, scope: str) -> bool:
        """Check if tenant context has a specific scope."""
        return scope in self.scopes or "*" in self.scopes
    
    def has_any_scope(self, scopes: List[str]) -> bool:
        """Check if tenant context has any of the specified scopes."""
        return any(s in self.scopes for s in scopes) or "*" in self.scopes


class Tenant(BaseModel):
    """Tenant configuration and metadata."""
    
    id: str = Field(..., description="Unique tenant identifier")
    name: str = Field(..., description="Human-readable tenant name")
    plan: str = Field(default="free", description="Subscription plan")
    max_connectors: int = Field(default=5, description="Maximum connectors allowed")
    rate_limit_multiplier: float = Field(default=1.0, description="Rate limit multiplier")
    created_at: datetime = Field(..., description="Tenant creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")
    is_active: bool = Field(default=True, description="Whether tenant is active")
    metadata: dict = Field(default_factory=dict, description="Additional tenant metadata")
    
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "tenant_abc123",
                "name": "Acme Corporation",
                "plan": "enterprise",
                "max_connectors": 100,
                "rate_limit_multiplier": 2.0,
                "created_at": "2024-01-01T00:00:00Z",
                "is_active": True,
            }
        }
    )


class TenantCreate(BaseModel):
    """Request model for creating a new tenant."""
    
    name: str = Field(..., min_length=1, max_length=255)
    plan: str = Field(default="free")
    metadata: Optional[dict] = None


class TenantUpdate(BaseModel):
    """Request model for updating a tenant."""
    
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    plan: Optional[str] = None
    is_active: Optional[bool] = None
    metadata: Optional[dict] = None


class TenantUsage(BaseModel):
    """Tenant usage statistics."""
    
    tenant_id: str
    active_connectors: int
    api_requests_today: int
    api_requests_this_month: int
    rate_limit_hits: int
    last_request_at: Optional[datetime] = None
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "tenant_id": "tenant_abc123",
                "active_connectors": 5,
                "api_requests_today": 1250,
                "api_requests_this_month": 35000,
                "rate_limit_hits": 3,
                "last_request_at": "2024-01-15T10:30:00Z",
            }
        }
    )


class TenantQuota(BaseModel):
    """Tenant quota information."""
    
    tenant_id: str
    max_connectors: int
    used_connectors: int
    remaining_connectors: int
    api_requests_per_day: int
    api_requests_per_month: int
    rate_limit_per_minute: int
    
    def is_at_limit(self) -> bool:
        """Check if tenant has reached connector limit."""
        return self.used_connectors >= self.max_connectors
    
    def usage_percentage(self) -> float:
        """Calculate connector usage percentage."""
        if self.max_connectors == 0:
            return 100.0
        return (self.used_connectors / self.max_connectors) * 100.0


class TenantSettings(BaseModel):
    """Tenant-specific settings and preferences."""
    
    tenant_id: str
    webhook_url: Optional[str] = None
    webhook_secret: Optional[str] = None
    notification_email: Optional[str] = None
    timezone: str = "UTC"
    language: str = "en"
    features: dict = Field(default_factory=dict)
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "tenant_id": "tenant_abc123",
                "webhook_url": "https://acme.com/webhooks/pnos",
                "timezone": "America/New_York",
                "language": "en",
                "features": {
                    "audit_logging": True,
                    "rate_limiting": True,
                }
            }
        }
    )