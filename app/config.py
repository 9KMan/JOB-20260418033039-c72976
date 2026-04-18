"""
Configuration management for PNOS Connector Framework.

Uses Pydantic Settings for environment variable management with validation.
"""

import os
from functools import lru_cache
from typing import Dict, List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    """Database connection settings."""
    
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/pnos",
        description="PostgreSQL connection string for async operations"
    )
    database_pool_size: int = Field(default=20, ge=1, le=100)
    database_max_overflow: int = Field(default=10, ge=0, le=50)
    database_echo: bool = Field(default=False)
    
    model_config = SettingsConfigDict(
        env_prefix="DATABASE_",
        case_sensitive=False
    )


class SecuritySettings(BaseSettings):
    """Security and authentication settings."""
    
    secret_key: str = Field(
        default="change-me-in-production-use-strong-secret-key",
        description="JWT signing key - MUST be changed in production"
    )
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=30, ge=1)
    refresh_token_expire_days: int = Field(default=7, ge=1)
    
    # Token encryption key for stored credentials (32 bytes base64 encoded)
    token_encryption_key: Optional[str] = Field(default=None)
    
    model_config = SettingsConfigDict(
        env_prefix="SECURITY_",
        case_sensitive=False
    )


class MicrosoftSettings(BaseSettings):
    """Microsoft Azure AD / Graph API settings."""
    
    microsoft_client_id: str = Field(default="", description="Azure AD application client ID")
    microsoft_client_secret: str = Field(default="", description="Azure AD application client secret")
    microsoft_tenant_id: str = Field(default="common", description="Azure AD tenant ID")
    microsoft_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/auth/microsoft/callback"
    )
    microsoft_scopes: List[str] = Field(
        default=[
            "User.Read",
            "Files.Read.All",
            "Mail.Read",
            "Sites.Read.All",
            "offline_access"
        ]
    )
    
    model_config = SettingsConfigDict(
        env_prefix="MICROSOFT_",
        case_sensitive=False
    )


class GoogleSettings(BaseSettings):
    """Google API / Workspace settings."""
    
    google_client_id: str = Field(default="", description="Google OAuth client ID")
    google_client_secret: str = Field(default="", description="Google OAuth client secret")
    google_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/auth/google/callback"
    )
    google_scopes: List[str] = Field(
        default=[
            "https://www.googleapis.com/auth/userinfo.email",
            "https://www.googleapis.com/auth/drive.readonly",
            "https://www.googleapis.com/auth/gmail.readonly",
        ]
    )
    # Path to service account JSON key file
    google_service_account_key: Optional[str] = Field(default=None)
    
    model_config = SettingsConfigDict(
        env_prefix="GOOGLE_",
        case_sensitive=False
    )


class SlackSettings(BaseSettings):
    """Slack API settings."""
    
    slack_client_id: str = Field(default="", description="Slack app client ID")
    slack_client_secret: str = Field(default="", description="Slack app client secret")
    slack_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/auth/slack/callback"
    )
    slack_scopes: List[str] = Field(
        default=[
            "channels:read",
            "chat:write",
            "files:read",
            "files:write",
            "users:read",
        ]
    )
    slack_signing_secret: str = Field(default="", description="Slack signing secret for verification")
    
    model_config = SettingsConfigDict(
        env_prefix="SLACK_",
        case_sensitive=False
    )


class SalesforceSettings(BaseSettings):
    """Salesforce API settings."""
    
    salesforce_client_id: str = Field(default="", description="Salesforce connected app client ID")
    salesforce_client_secret: str = Field(default="", description="Salesforce connected app client secret")
    salesforce_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/auth/salesforce/callback"
    )
    salesforce_scopes: List[str] = Field(
        default=[
            "api",
            "refresh_token",
        ]
    )
    salesforce_login_url: str = Field(
        default="https://login.salesforce.com",
        description="Salesforce login URL (production)"
    )
    salesforce_sandbox_url: str = Field(
        default="https://test.salesforce.com",
        description="Salesforce sandbox URL"
    )
    salesforce_is_sandbox: bool = Field(default=False)
    
    model_config = SettingsConfigDict(
        env_prefix="SALESFORCE_",
        case_sensitive=False
    )


class HubSpotSettings(BaseSettings):
    """HubSpot API settings."""
    
    hubspot_client_id: str = Field(default="", description="HubSpot app client ID")
    hubspot_client_secret: str = Field(default="", description="HubSpot app client secret")
    hubspot_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/auth/hubspot/callback"
    )
    hubspot_scopes: List[str] = Field(
        default=[
            "oauth",
            "crm.objects.contacts.read",
            "crm.objects.companies.read",
        ]
    )
    
    model_config = SettingsConfigDict(
        env_prefix="HUBSPOT_",
        case_sensitive=False
    )


class SAPSettings(BaseSettings):
    """SAP S/4HANA API settings."""
    
    sap_client_id: str = Field(default="", description="SAP OAuth client ID")
    sap_client_secret: str = Field(default="", description="SAP OAuth client secret")
    sap_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/auth/sap/callback"
    )
    sap_token_url: str = Field(
        default="https://your-sap-system.com/oauth/token",
        description="SAP token endpoint URL"
    )
    sap_api_base_url: str = Field(
        default="https://your-sap-system.com",
        description="SAP OData API base URL"
    )
    sap_scopes: List[str] = Field(
        default=[
            "API_BUSINESS_PARTNER",
            "API_OPPORTUNITY",
        ]
    )
    
    model_config = SettingsConfigDict(
        env_prefix="SAP_",
        case_sensitive=False
    )


class RateLimitSettings(BaseSettings):
    """Rate limiting configuration."""
    
    rate_limit_enabled: bool = Field(default=True)
    rate_limit_requests_per_minute: int = Field(default=60, ge=1)
    rate_limit_burst_size: int = Field(default=10, ge=1)
    
    model_config = SettingsConfigDict(
        env_prefix="RATE_LIMIT_",
        case_sensitive=False
    )


class Settings(BaseSettings):
    """
    Main application settings combining all configuration sections.
    
    Loads configuration from environment variables with sensible defaults
    for development. All sensitive values should be overridden in production.
    """
    
    app_name: str = Field(default="PNOS Connector Framework")
    app_version: str = Field(default="1.0.0")
    debug: bool = Field(default=False, description="Enable debug mode")
    
    # CORS settings
    cors_origins: List[str] = Field(
        default=["http://localhost:3000", "http://localhost:8080"],
        description="Allowed CORS origins"
    )
    cors_allow_credentials: bool = Field(default=True)
    cors_allow_methods: List[str] = Field(
        default=["GET", "POST", "PUT", "DELETE", "OPTIONS"]
    )
    cors_allow_headers: List[str] = Field(
        default=["*"]
    )
    
    # Sub-settings
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    microsoft: MicrosoftSettings = Field(default_factory=MicrosoftSettings)
    google: GoogleSettings = Field(default_factory=GoogleSettings)
    slack: SlackSettings = Field(default_factory=SlackSettings)
    salesforce: SalesforceSettings = Field(default_factory=SalesforceSettings)
    hubspot: HubSpotSettings = Field(default_factory=HubSpotSettings)
    sap: SAPSettings = Field(default_factory=SAPSettings)
    rate_limit: RateLimitSettings = Field(default_factory=RateLimitSettings)
    
    # Webhook settings
    webhook_secret: Optional[str] = Field(default=None, description="Global webhook validation secret")
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )
    
    @field_validator("debug", mode="after")
    @classmethod
    def validate_debug(cls, v: bool, info) -> bool:
        """Log debug mode status on initialization."""
        if v:
            import logging
            logging.getLogger(__name__).warning("Debug mode is enabled - do not use in production")
        return v
    
    def getmicrosoft_config(self) -> Dict[str, str]:
        """Get Microsoft OAuth configuration dictionary."""
        return {
            "client_id": self.microsoft.microsoft_client_id,
            "client_secret": self.microsoft.microsoft_client_secret,
            "tenant_id": self.microsoft.microsoft_tenant_id,
            "redirect_uri": self.microsoft.microsoft_redirect_uri,
            "scopes": self.microsoft.microsoft_scopes,
        }
    
    def get_google_config(self) -> Dict[str, str]:
        """Get Google OAuth configuration dictionary."""
        return {
            "client_id": self.google.google_client_id,
            "client_secret": self.google.google_client_secret,
            "redirect_uri": self.google.google_redirect_uri,
            "scopes": self.google.google_scopes,
            "service_account_key": self.google.google_service_account_key,
        }
    
    def get_slack_config(self) -> Dict[str, str]:
        """Get Slack OAuth configuration dictionary."""
        return {
            "client_id": self.slack.slack_client_id,
            "client_secret": self.slack.slack_client_secret,
            "redirect_uri": self.slack.slack_redirect_uri,
            "scopes": self.slack.slack_scopes,
            "signing_secret": self.slack.slack_signing_secret,
        }


@lru_cache()
def get_settings() -> Settings:
    """
    Get cached settings instance.
    
    Uses lru_cache to ensure settings are only loaded once and reused
    across all requests, improving performance.
    
    Returns:
        Settings: Application settings singleton
    """
    return Settings()


# Convenience function for dependency injection
def get_database_url() -> str:
    """Get database URL from settings."""
    return get_settings().database.database_url