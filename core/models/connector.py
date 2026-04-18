"""
Connector data models.

Defines Pydantic models for connector configuration, state,
and API request/response schemas.
"""

from abc import ABC
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, ConfigDict


class ConnectorType(str, Enum):
    """Supported connector types."""
    
    # Microsoft
    MICROSOFT_ONEDRIVE = "microsoft_onedrive"
    MICROSOFT_OUTLOOK = "microsoft_outlook"
    MICROSOFT_SHAREPOINT = "microsoft_sharepoint"
    
    # Google
    GOOGLE_DRIVE = "google_drive"
    GOOGLE_GMAIL = "google_gmail"
    
    # Slack
    SLACK = "slack"
    
    # CRM / Sales
    SALESFORCE = "salesforce"
    HUBSPOT = "hubspot"
    
    # Enterprise
    SAP = "sap"
    
    @classmethod
    def is_microsoft(cls, connector_type: str) -> bool:
        """Check if connector type is Microsoft."""
        return connector_type.startswith("microsoft_")
    
    @classmethod
    def is_google(cls, connector_type: str) -> bool:
        """Check if connector type is Google."""
        return connector_type.startswith("google_")
    
    @classmethod
    def get_provider(cls, connector_type: str) -> str:
        """Get provider name from connector type."""
        if cls.is_microsoft(connector_type):
            return "microsoft"
        elif cls.is_google(connector_type):
            return "google"
        elif connector_type == "slack":
            return "slack"
        elif connector_type == "salesforce":
            return "salesforce"
        elif connector_type == "hubspot":
            return "hubspot"
        elif connector_type == "sap":
            return "sap"
        return "unknown"


class ConnectorStatus(str, Enum):
    """Connector connection status."""
    
    PENDING = "pending"
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    ERROR = "error"
    EXPIRED = "expired"


class ConnectorCapability(str, Enum):
    """Connector operation capabilities."""
    
    READ = "read"
    WRITE = "write"
    MODIFY = "modify"
    DELETE = "delete"
    WEBHOOK = "webhook"


class ConnectorResult(BaseModel):
    """
    Result of a connector operation.
    
    Encapsulates the outcome of any connector operation including
    success/failure status, returned data, and rate limit information.
    """
    
    success: bool = Field(..., description="Whether the operation succeeded")
    data: Optional[Any] = Field(None, description="Operation result data")
    error: Optional[str] = Field(None, description="Error message if failed")
    rate_limit_remaining: Optional[int] = Field(
        None,
        description="Remaining API calls in current window"
    )
    retry_after: Optional[int] = Field(
        None,
        description="Seconds to wait before retrying (on rate limit)"
    )
    
    model_config = ConfigDict(
        arbitrary_types_allowed=True,
        json_schema_extra={
            "example": {
                "success": True,
                "data": {"id": "123", "name": "Document"},
                "rate_limit_remaining": 45,
            }
        }
    )
    
    @classmethod
    def success_result(cls, data: Any = None, rate_limit_remaining: int = None) -> "ConnectorResult":
        """Create a successful result."""
        return cls(
            success=True,
            data=data,
            rate_limit_remaining=rate_limit_remaining,
        )
    
    @classmethod
    def error_result(cls, error: str, retry_after: int = None) -> "ConnectorResult":
        """Create an error result."""
        return cls(
            success=False,
            error=error,
            retry_after=retry_after,
        )


class ConnectorConfig(BaseModel):
    """Base connector configuration."""
    
    timeout_seconds: int = Field(default=30, ge=1, le=300)
    max_retries: int = Field(default=3, ge=0, le=10)
    retry_delay_seconds: float = Field(default=1.0, ge=0.1, le=60.0)
    rate_limit_per_minute: Optional[int] = Field(None, description="Override default rate limit")


class ConnectorCreate(BaseModel):
    """Request model for creating a new connector."""
    
    connector_type: str = Field(
        ...,
        description="Type of connector to create",
        examples=["microsoft_onedrive", "google_drive", "slack"]
    )
    name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Human-readable name for the connector"
    )
    credentials: Dict[str, str] = Field(
        ...,
        description="OAuth credentials or API keys for the connector",
    )
    config: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Additional connector configuration"
    )
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "connector_type": "microsoft_onedrive",
                "name": "Corporate OneDrive",
                "credentials": {
                    "access_token": "eyJ...",
                    "refresh_token": "refresh...",
                },
                "config": {
                    "timeout_seconds": 60,
                }
            }
        }
    )


class ConnectorUpdate(BaseModel):
    """Request model for updating a connector."""
    
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    credentials: Optional[Dict[str, str]] = None
    config: Optional[Dict[str, Any]] = None


class ConnectorResponse(BaseModel):
    """Response model for a connector."""
    
    id: str = Field(..., description="Unique connector identifier")
    connector_type: str = Field(..., description="Type of connector")
    name: str = Field(..., description="Human-readable name")
    status: ConnectorStatus = Field(..., description="Connection status")
    tenant_id: str = Field(..., description="Owner tenant ID")
    capabilities: List[str] = Field(default_factory=list, description="Supported operations")
    created_at: datetime = Field(..., description="Creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")
    last_heartbeat: Optional[datetime] = Field(None, description="Last successful operation")
    error_message: Optional[str] = Field(None, description="Current error state")
    config: Dict[str, Any] = Field(default_factory=dict, description="Connector configuration")
    
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "conn_abc123",
                "connector_type": "microsoft_onedrive",
                "name": "Corporate OneDrive",
                "status": "connected",
                "tenant_id": "tenant_xyz",
                "capabilities": ["read", "write"],
                "created_at": "2024-01-15T10:30:00Z",
                "updated_at": "2024-01-15T10:30:00Z",
            }
        }
    )


class ConnectorListResponse(BaseModel):
    """Response model for listing connectors."""
    
    connectors: List[ConnectorResponse] = Field(..., description="List of connectors")
    total: int = Field(..., description="Total number of connectors matching query")
    limit: int = Field(..., description="Page size limit")
    offset: int = Field(..., description="Number of items skipped")


class ConnectorHealthResponse(BaseModel):
    """Response model for connector health check."""
    
    connector_id: str = Field(..., description="Connector identifier")
    status: ConnectorStatus = Field(..., description="Current status")
    last_heartbeat: Optional[datetime] = Field(None, description="Last heartbeat timestamp")
    rate_limit_remaining: Optional[int] = Field(None, description="Remaining API quota")
    rate_limit_limit: Optional[int] = Field(None, description="Total API quota")
    rate_limit_reset: Optional[datetime] = Field(None, description="When rate limit resets")
    error_message: Optional[str] = Field(None, description="Error if in failed state")


class ConnectorMetadata(BaseModel):
    """Metadata for a connector type."""
    
    type: ConnectorType
    display_name: str
    description: str
    provider: str
    capabilities: List[ConnectorCapability]
    auth_type: str  # "oauth2", "api_key", "basic"
    documentation_url: Optional[str] = None
    icon_url: Optional[str] = None
    
    @classmethod
    def get_all_metadata(cls) -> List["ConnectorMetadata"]:
        """Get metadata for all supported connector types."""
        return [
            # Microsoft
            ConnectorMetadata(
                type=ConnectorType.MICROSOFT_ONEDRIVE,
                display_name="Microsoft OneDrive",
                description="Access and manage files in OneDrive",
                provider="microsoft",
                capabilities=[ConnectorCapability.READ, ConnectorCapability.WRITE, ConnectorCapability.MODIFY, ConnectorCapability.DELETE],
                auth_type="oauth2",
                documentation_url="https://docs.microsoft.com/onedrive/",
            ),
            ConnectorMetadata(
                type=ConnectorType.MICROSOFT_OUTLOOK,
                display_name="Microsoft Outlook",
                description="Access email, calendar, and contacts",
                provider="microsoft",
                capabilities=[ConnectorCapability.READ, ConnectorCapability.WRITE],
                auth_type="oauth2",
                documentation_url="https://docs.microsoft.com/outlook/",
            ),
            ConnectorMetadata(
                type=ConnectorType.MICROSOFT_SHAREPOINT,
                display_name="Microsoft SharePoint",
                description="Access SharePoint sites and document libraries",
                provider="microsoft",
                capabilities=[ConnectorCapability.READ, ConnectorCapability.WRITE, ConnectorCapability.MODIFY, ConnectorCapability.DELETE],
                auth_type="oauth2",
                documentation_url="https://docs.microsoft.com/sharepoint/",
            ),
            # Google
            ConnectorMetadata(
                type=ConnectorType.GOOGLE_DRIVE,
                display_name="Google Drive",
                description="Access files in Google Drive",
                provider="google",
                capabilities=[ConnectorCapability.READ, ConnectorCapability.WRITE, ConnectorCapability.MODIFY, ConnectorCapability.DELETE],
                auth_type="oauth2",
                documentation_url="https://developers.google.com/drive/",
            ),
            ConnectorMetadata(
                type=ConnectorType.GOOGLE_GMAIL,
                display_name="Gmail",
                description="Access and manage Gmail messages",
                provider="google",
                capabilities=[ConnectorCapability.READ, ConnectorCapability.WRITE],
                auth_type="oauth2",
                documentation_url="https://developers.google.com/gmail/",
            ),
            # Slack
            ConnectorMetadata(
                type=ConnectorType.SLACK,
                display_name="Slack",
                description="Access Slack channels, messages, and files",
                provider="slack",
                capabilities=[ConnectorCapability.READ, ConnectorCapability.WRITE, ConnectorCapability.WEBHOOK],
                auth_type="oauth2",
                documentation_url="https://api.slack.com/",
            ),
            # Salesforce
            ConnectorMetadata(
                type=ConnectorType.SALESFORCE,
                display_name="Salesforce",
                description="Access Salesforce CRM data",
                provider="salesforce",
                capabilities=[ConnectorCapability.READ, ConnectorCapability.WRITE, ConnectorCapability.MODIFY, ConnectorCapability.DELETE],
                auth_type="oauth2",
                documentation_url="https://developer.salesforce.com/docs/",
            ),
            # HubSpot
            ConnectorMetadata(
                type=ConnectorType.HUBSPOT,
                display_name="HubSpot",
                description="Access HubSpot CRM and marketing data",
                provider="hubspot",
                capabilities=[ConnectorCapability.READ, ConnectorCapability.WRITE],
                auth_type="oauth2",
                documentation_url="https://developers.hubspot.com/docs/overview",
            ),
            # SAP
            ConnectorMetadata(
                type=ConnectorType.SAP,
                display_name="SAP S/4HANA",
                description="Access SAP business data via OData API",
                provider="sap",
                capabilities=[ConnectorCapability.READ, ConnectorCapability.WRITE],
                auth_type="oauth2",
                documentation_url="https://developers.sap.com/",
            ),
        ]