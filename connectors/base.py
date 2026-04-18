"""
Abstract base connector class.

Defines the interface that all service connectors must implement,
providing a consistent API for file operations across different services.
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ConnectorCapability(str, Enum):
    """Connector operation capabilities."""
    
    READ = "read"
    WRITE = "write"
    MODIFY = "modify"
    DELETE = "delete"
    WEBHOOK = "webhook"
    SEARCH = "search"
    BATCH = "batch"


@dataclass
class ConnectorResult:
    """
    Result of a connector operation.
    
    Encapsulates the outcome of any connector operation including
    success/failure status, returned data, and rate limit information.
    """
    
    success: bool
    data: Any = None
    error: Optional[str] = None
    rate_limit_remaining: Optional[int] = None
    rate_limit_limit: Optional[int] = None
    retry_after: Optional[int] = None
    
    @classmethod
    def success_result(
        cls,
        data: Any = None,
        rate_limit_remaining: int = None,
        rate_limit_limit: int = None,
    ) -> "ConnectorResult":
        """Create a successful result."""
        return cls(
            success=True,
            data=data,
            rate_limit_remaining=rate_limit_remaining,
            rate_limit_limit=rate_limit_limit,
        )
    
    @classmethod
    def error_result(
        cls,
        error: str,
        retry_after: int = None,
    ) -> "ConnectorResult":
        """Create an error result."""
        return cls(
            success=False,
            error=error,
            retry_after=retry_after,
        )


@dataclass
class ConnectorHealth:
    """Health status of a connector."""
    
    connected: bool
    latency_ms: Optional[float] = None
    last_heartbeat: Optional[datetime] = None
    rate_limit_remaining: Optional[int] = None
    rate_limit_limit: Optional[int] = None
    error: Optional[str] = None


class BaseConnector(ABC):
    """
    Abstract base class for all service connectors.
    
    Defines the interface that must be implemented by connectors
    for Microsoft, Google, Slack, Salesforce, and other services.
    
    All operations are tenant-scoped and support async operation.
    """
    
    def __init__(
        self,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ):
        """
        Initialize base connector.
        
        Args:
            tenant_id: Unique tenant identifier for isolation
            credentials: OAuth tokens or API keys
            config: Optional connector configuration
        """
        self.tenant_id = tenant_id
        self.credentials = credentials
        self.config = config or {}
        self._logger = logging.getLogger(self.__class__.__name__)
        
        # Track connection state
        self._connected = False
        self._connected_at: Optional[datetime] = None
        self._last_activity: Optional[datetime] = None
        
        # Rate limit tracking
        self._rate_limit_remaining: Optional[int] = None
        self._rate_limit_limit: Optional[int] = None
        self._rate_limit_reset: Optional[datetime] = None
    
    @property
    def connector_type(self) -> str:
        """Get the connector type identifier."""
        return self.__class__.__name__.replace("Connector", "").lower()
    
    @property
    def is_connected(self) -> bool:
        """Check if connector is currently connected."""
        return self._connected
    
    @property
    def capabilities(self) -> List[ConnectorCapability]:
        """Get list of supported capabilities."""
        return []
    
    @abstractmethod
    async def connect(self) -> ConnectorResult:
        """
        Establish connection to the service.
        
        Returns:
            ConnectorResult indicating success or failure
        """
        pass
    
    @abstractmethod
    async def disconnect(self) -> ConnectorResult:
        """
        Close connection to the service.
        
        Returns:
            ConnectorResult indicating success or failure
        """
        pass
    
    @abstractmethod
    async def read(
        self,
        resource: str,
        path: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Read data from the service.
        
        Args:
            resource: Resource type (e.g., 'file', 'email', 'message')
            path: Resource path or identifier
            **kwargs: Additional operation-specific parameters
            
        Returns:
            ConnectorResult with data or error
        """
        pass
    
    @abstractmethod
    async def write(
        self,
        resource: str,
        data: Dict[str, Any],
        path: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Write data to the service.
        
        Args:
            resource: Resource type
            data: Data to write
            path: Destination path or identifier
            **kwargs: Additional parameters
            
        Returns:
            ConnectorResult indicating success or failure
        """
        pass
    
    @abstractmethod
    async def modify(
        self,
        resource: str,
        resource_id: str,
        data: Dict[str, Any],
        **kwargs
    ) -> ConnectorResult:
        """
        Modify existing data in the service.
        
        Args:
            resource: Resource type
            resource_id: Identifier of resource to modify
            data: Modification data
            **kwargs: Additional parameters
            
        Returns:
            ConnectorResult indicating success or failure
        """
        pass
    
    @abstractmethod
    async def delete(
        self,
        resource: str,
        resource_id: str,
        **kwargs
    ) -> ConnectorResult:
        """
        Delete data from the service.
        
        Args:
            resource: Resource type
            resource_id: Identifier of resource to delete
            **kwargs: Additional parameters
            
        Returns:
            ConnectorResult indicating success or failure
        """
        pass
    
    async def refresh_token(self) -> ConnectorResult:
        """
        Refresh authentication token.
        
        Returns:
            ConnectorResult with new token data or error
        """
        return ConnectorResult.error_result("Token refresh not supported")
    
    async def get_rate_limit_status(self) -> Dict[str, Any]:
        """
        Get current rate limit status.
        
        Returns:
            Dict with remaining, limit, and reset info
        """
        return {
            "remaining": self._rate_limit_remaining,
            "limit": self._rate_limit_limit,
            "reset": self._rate_limit_reset.isoformat() if self._rate_limit_reset else None,
        }
    
    async def health_check(self) -> ConnectorHealth:
        """
        Check connector health.
        
        Returns:
            ConnectorHealth with current status
        """
        import time
        start = time.time()
        
        try:
            if not self._connected:
                return ConnectorHealth(
                    connected=False,
                    error="Not connected",
                )
            
            # Simple API call to verify connection
            result = await self.read(resource="health", path="/")
            
            return ConnectorHealth(
                connected=result.success,
                latency_ms=int((time.time() - start) * 1000),
                last_heartbeat=self._last_activity,
                rate_limit_remaining=self._rate_limit_remaining,
                rate_limit_limit=self._rate_limit_limit,
                error=result.error if not result.success else None,
            )
        except Exception as e:
            return ConnectorHealth(
                connected=False,
                latency_ms=int((time.time() - start) * 1000),
                error=str(e),
            )
    
    def _update_activity(self) -> None:
        """Update last activity timestamp."""
        self._last_activity = datetime.utcnow()
    
    def _parse_rate_limit_headers(self, headers: Dict[str, str]) -> None:
        """Parse rate limit information from response headers."""
        # Different services use different header names
        if "X-RateLimit-Remaining" in headers:
            try:
                self._rate_limit_remaining = int(headers["X-RateLimit-Remaining"])
            except (ValueError, TypeError):
                pass
        
        if "X-RateLimit-Limit" in headers:
            try:
                self._rate_limit_limit = int(headers["X-RateLimit-Limit"])
            except (ValueError, TypeError):
                pass
        
        if "X-RateLimit-Reset" in headers:
            try:
                reset_ts = int(headers["X-RateLimit-Reset"])
                self._rate_limit_reset = datetime.fromtimestamp(reset_ts)
            except (ValueError, TypeError):
                pass
    
    def _update_from_result(self, result: ConnectorResult) -> None:
        """Update internal state from operation result."""
        if result.rate_limit_remaining is not None:
            self._rate_limit_remaining = result.rate_limit_remaining
    
    async def __aenter__(self) -> "BaseConnector":
        """Async context manager entry."""
        await self.connect()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.disconnect()


class ConnectorRegistry:
    """
    Registry for connector types.
    
    Maintains a mapping of connector type names to their classes
    for dynamic connector instantiation.
    """
    
    _connectors: Dict[str, type] = {}
    _logger = logging.getLogger(__name__)
    
    @classmethod
    def register(cls, connector_type: str, connector_class: type) -> None:
        """Register a connector class."""
        cls._connectors[connector_type] = connector_class
        cls._logger.info(f"Registered connector type: {connector_type}")
    
    @classmethod
    def get(cls, connector_type: str) -> Optional[type]:
        """Get connector class by type."""
        return cls._connectors.get(connector_type)
    
    @classmethod
    def create(
        cls,
        connector_type: str,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ) -> Optional[BaseConnector]:
        """
        Create a connector instance by type.
        
        Args:
            connector_type: Type identifier
            tenant_id: Tenant for isolation
            credentials: Authentication credentials
            config: Optional configuration
            
        Returns:
            Connector instance or None
        """
        connector_class = cls.get(connector_type)
        if connector_class is None:
            cls._logger.error(f"Unknown connector type: {connector_type}")
            return None
        
        return connector_class(
            tenant_id=tenant_id,
            credentials=credentials,
            config=config,
        )
    
    @classmethod
    def available_types(cls) -> List[str]:
        """Get list of available connector types."""
        return list(cls._connectors.keys())