"""
Tests for base connector functionality.

Tests the abstract base connector class and common functionality.
"""

import pytest
from unittest.mock import MagicMock, AsyncMock

from connectors.base import (
    BaseConnector,
    ConnectorCapability,
    ConnectorResult,
    ConnectorHealth,
)


class MockConnector(BaseConnector):
    """Mock implementation of BaseConnector for testing."""
    
    def __init__(self, tenant_id: str, credentials: dict, config: dict = None):
        super().__init__(tenant_id, credentials, config)
        self._connect_called = False
        self._disconnect_called = False
        self._read_called = False
        self._write_called = False
    
    @property
    def capabilities(self) -> list:
        return [ConnectorCapability.READ, ConnectorCapability.WRITE]
    
    async def connect(self) -> ConnectorResult:
        self._connect_called = True
        self._connected = True
        return ConnectorResult.success_result()
    
    async def disconnect(self) -> ConnectorResult:
        self._disconnect_called = True
        self._connected = False
        return ConnectorResult.success_result()
    
    async def read(self, resource: str, path: str = None, **kwargs) -> ConnectorResult:
        self._read_called = True
        return ConnectorResult.success_result(
            data={"id": "test123", "resource": resource}
        )
    
    async def write(self, resource: str, data: dict, path: str = None, **kwargs) -> ConnectorResult:
        self._write_called = True
        return ConnectorResult.success_result(data={"id": "test456"})
    
    async def modify(self, resource: str, resource_id: str, data: dict, **kwargs) -> ConnectorResult:
        return ConnectorResult.success_result(data={"id": resource_id, "modified": True})
    
    async def delete(self, resource: str, resource_id: str, **kwargs) -> ConnectorResult:
        return ConnectorResult.success_result()


class TestConnectorResult:
    """Tests for ConnectorResult dataclass."""
    
    def test_success_result(self):
        """Test creating a successful result."""
        result = ConnectorResult.success_result(
            data={"key": "value"},
            rate_limit_remaining=45,
        )
        
        assert result.success is True
        assert result.data == {"key": "value"}
        assert result.rate_limit_remaining == 45
        assert result.error is None
    
    def test_error_result(self):
        """Test creating an error result."""
        result = ConnectorResult.error_result(
            error="Something went wrong",
            retry_after=60,
        )
        
        assert result.success is False
        assert result.error == "Something went wrong"
        assert result.retry_after == 60
        assert result.data is None
    
    def test_error_result_no_retry(self):
        """Test creating an error result without retry."""
        result = ConnectorResult.error_result(error="Test error")
        
        assert result.success is False
        assert result.error == "Test error"
        assert result.retry_after is None


class TestBaseConnector:
    """Tests for BaseConnector abstract class."""
    
    @pytest.fixture
    def connector(self, mock_tenant_id, mock_credentials, mock_connector_config):
        """Create a mock connector for testing."""
        return MockConnector(mock_tenant_id, mock_credentials, mock_connector_config)
    
    def test_connector_initialization(self, connector, mock_tenant_id):
        """Test connector initializes with correct properties."""
        assert connector.tenant_id == mock_tenant_id
        assert connector.is_connected is False
    
    def test_capabilities_property(self, connector):
        """Test capabilities property returns correct values."""
        caps = connector.capabilities
        assert ConnectorCapability.READ in caps
        assert ConnectorCapability.WRITE in caps
        assert ConnectorCapability.DELETE not in caps
    
    @pytest.mark.asyncio
    async def test_connect(self, connector):
        """Test connect method."""
        result = await connector.connect()
        
        assert result.success is True
        assert connector.is_connected is True
        assert connector._connect_called is True
    
    @pytest.mark.asyncio
    async def test_disconnect(self, connector):
        """Test disconnect method."""
        await connector.connect()
        result = await connector.disconnect()
        
        assert result.success is True
        assert connector.is_connected is False
        assert connector._disconnect_called is True
    
    @pytest.mark.asyncio
    async def test_read(self, connector):
        """Test read method."""
        result = await connector.read("file", path="/test/path")
        
        assert result.success is True
        assert result.data["resource"] == "file"
        assert connector._read_called is True
    
    @pytest.mark.asyncio
    async def test_write(self, connector):
        """Test write method."""
        result = await connector.write("file", data={"content": "test"})
        
        assert result.success is True
        assert result.data["id"] == "test456"
        assert connector._write_called is True
    
    @pytest.mark.asyncio
    async def test_modify(self, connector):
        """Test modify method."""
        result = await connector.modify("file", "test123", data={"content": "updated"})
        
        assert result.success is True
        assert result.data["modified"] is True
    
    @pytest.mark.asyncio
    async def test_delete(self, connector):
        """Test delete method."""
        result = await connector.delete("file", "test123")
        
        assert result.success is True
    
    @pytest.mark.asyncio
    async def test_refresh_token_not_supported(self, connector):
        """Test that refresh_token returns error when not supported."""
        result = await connector.refresh_token()
        
        assert result.success is False
        assert "not supported" in result.error.lower()
    
    @pytest.mark.asyncio
    async def test_get_rate_limit_status(self, connector):
        """Test rate limit status retrieval."""
        status = await connector.get_rate_limit_status()
        
        assert "remaining" in status
        assert "limit" in status
        assert "reset" in status
    
    @pytest.mark.asyncio
    async def test_health_check_disconnected(self, connector):
        """Test health check when disconnected."""
        health = await connector.health_check()
        
        assert health.connected is False
        assert health.error == "Not connected"
    
    @pytest.mark.asyncio
    async def test_health_check_connected(self, connector):
        """Test health check when connected."""
        await connector.connect()
        health = await connector.health_check()
        
        # Should succeed with current implementation
        assert health.connected is True
    
    @pytest.mark.asyncio
    async def test_async_context_manager(self, mock_tenant_id, mock_credentials):
        """Test connector as async context manager."""
        async with MockConnector(mock_tenant_id, mock_credentials) as connector:
            assert connector.is_connected is True
        
        # After exiting context, should be disconnected
        # Note: This depends on disconnect being called


class TestConnectorHealth:
    """Tests for ConnectorHealth dataclass."""
    
    def test_health_creation(self):
        """Test creating a health status."""
        from datetime import datetime
        
        health = ConnectorHealth(
            connected=True,
            latency_ms=45.5,
            last_heartbeat=datetime.utcnow(),
            rate_limit_remaining=40,
            rate_limit_limit=60,
        )
        
        assert health.connected is True
        assert health.latency_ms == 45.5
        assert health.rate_limit_remaining == 40
        assert health.rate_limit_limit == 60
        assert health.error is None


class TestConnectorRegistry:
    """Tests for ConnectorRegistry class."""
    
    def test_register_connector(self):
        """Test registering a connector type."""
        from connectors.base import ConnectorRegistry
        
        class TestConnector(BaseConnector):
            async def connect(self): pass
            async def disconnect(self): pass
            async def read(self, resource, path=None, **kwargs): pass
            async def write(self, resource, data, path=None, **kwargs): pass
            async def modify(self, resource, resource_id, data, **kwargs): pass
            async def delete(self, resource, resource_id, **kwargs): pass
        
        ConnectorRegistry.register("test_connector", TestConnector)
        
        assert ConnectorRegistry.get("test_connector") == TestConnector
    
    def test_create_connector(self):
        """Test creating a connector instance."""
        from connectors.base import ConnectorRegistry
        
        class TestConnector(BaseConnector):
            async def connect(self): pass
            async def disconnect(self): pass
            async def read(self, resource, path=None, **kwargs): pass
            async def write(self, resource, data, path=None, **kwargs): pass
            async def modify(self, resource, resource_id, data, **kwargs): pass
            async def delete(self, resource, resource_id, **kwargs): pass
        
        ConnectorRegistry.register("test_connector_v2", TestConnector)
        
        connector = ConnectorRegistry.create(
            "test_connector_v2",
            "tenant_123",
            {"access_token": "test"},
        )
        
        assert connector is not None
        assert isinstance(connector, TestConnector)
    
    def test_create_unknown_connector(self):
        """Test creating an unknown connector type returns None."""
        from connectors.base import ConnectorRegistry
        
        connector = ConnectorRegistry.create(
            "unknown_connector",
            "tenant_123",
            {"access_token": "test"},
        )
        
        assert connector is None
    
    def test_available_types(self):
        """Test getting available connector types."""
        from connectors.base import ConnectorRegistry
        
        types = ConnectorRegistry.available_types()
        assert isinstance(types, list)