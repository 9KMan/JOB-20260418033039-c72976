"""Database repositories initialization."""

from db.repositories.connector_repo import ConnectorRepository
from db.repositories.tenant_repo import TenantRepository

__all__ = ["ConnectorRepository", "TenantRepository"]