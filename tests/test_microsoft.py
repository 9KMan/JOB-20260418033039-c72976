"""
Tests for Microsoft connector functionality.

Tests OneDrive, Outlook, and SharePoint connector implementations.
"""

import pytest
from unittest.mock import MagicMock, AsyncMock, patch
import httpx

from connectors.microsoft.onedrive import OneDriveConnector
from connectors.microsoft.outlook import OutlookConnector
from connectors.microsoft.sharepoint import SharePointConnector
from connectors.base import ConnectorResult, ConnectorCapability


class TestOneDriveConnector:
    """Tests for OneDrive connector."""
    
    @pytest.fixture
    def onedrive_connector(self, mock_tenant_id, mock_credentials):
        """Create OneDrive connector for testing."""
        return OneDriveConnector(
            tenant_id=mock_tenant_id,
            credentials=mock_credentials,
        )
    
    def test_connector_type(self, onedrive_connector):
        """Test connector type identification."""
        assert "onedrive" in onedrive_connector.connector_type.lower()
    
    def test_capabilities(self, onedrive_connector):
        """Test connector capabilities."""
        caps = onedrive_connector.capabilities
        
        assert ConnectorCapability.READ in caps
        assert ConnectorCapability.WRITE in caps
        assert ConnectorCapability.MODIFY in caps
        assert ConnectorCapability.DELETE in caps
    
    @pytest.mark.asyncio
    async def test_connect_success(self, onedrive_connector):
        """Test successful connection."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"userPrincipalName": "test@example.com"}
        
        with patch.object(httpx.AsyncClient, '__init__', return_value=None):
            with patch.object(httpx.AsyncClient, 'get', return_value=mock_response):
                with patch.object(httpx.AsyncClient, 'aclose', return_value=None):
                    # Create connector and call connect
                    result = await onedrive_connector.connect()
                    
                    assert result.success is True
    
    @pytest.mark.asyncio
    async def test_connect_auth_failure(self, onedrive_connector):
        """Test connection with auth failure."""
        mock_response = MagicMock()
        mock_response.status_code = 401
        
        with patch.object(httpx.AsyncClient, '__init__', return_value=None):
            with patch.object(httpx.AsyncClient, 'get', return_value=mock_response):
                result = await onedrive_connector.connect()
                
                assert result.success is False
    
    @pytest.mark.asyncio
    async def test_read_file_not_connected(self, onedrive_connector):
        """Test reading without connection."""
        result = await onedrive_connector.read("file", path="/test.txt")
        
        assert result.success is False
        assert "not connected" in result.error.lower()
    
    @pytest.mark.asyncio
    async def test_write_file_not_connected(self, onedrive_connector):
        """Test writing without connection."""
        result = await onedrive_connector.write("file", data=b"test content")
        
        assert result.success is False


class TestOutlookConnector:
    """Tests for Outlook connector."""
    
    @pytest.fixture
    def outlook_connector(self, mock_tenant_id, mock_credentials):
        """Create Outlook connector for testing."""
        return OutlookConnector(
            tenant_id=mock_tenant_id,
            credentials=mock_credentials,
        )
    
    def test_connector_type(self, outlook_connector):
        """Test connector type identification."""
        assert "outlook" in outlook_connector.connector_type.lower()
    
    def test_capabilities(self, outlook_connector):
        """Test connector capabilities."""
        caps = outlook_connector.capabilities
        
        assert ConnectorCapability.READ in caps
        assert ConnectorCapability.WRITE in caps
        assert ConnectorCapability.DELETE not in caps
    
    @pytest.mark.asyncio
    async def test_read_message_not_connected(self, outlook_connector):
        """Test reading message without connection."""
        result = await outlook_connector.read("message", message_id="test123")
        
        assert result.success is False
    
    @pytest.mark.asyncio
    async def test_write_message_not_connected(self, outlook_connector):
        """Test writing message without connection."""
        result = await outlook_connector.write(
            "message",
            data={"to": "test@example.com", "subject": "Test"}
        )
        
        assert result.success is False


class TestSharePointConnector:
    """Tests for SharePoint connector."""
    
    @pytest.fixture
    def sharepoint_connector(self, mock_tenant_id, mock_credentials):
        """Create SharePoint connector for testing."""
        return SharePointConnector(
            tenant_id=mock_tenant_id,
            credentials=mock_credentials,
            config={"site_id": "test_site_123"},
        )
    
    def test_connector_type(self, sharepoint_connector):
        """Test connector type identification."""
        assert "sharepoint" in sharepoint_connector.connector_type.lower()
    
    def test_capabilities(self, sharepoint_connector):
        """Test connector capabilities."""
        caps = sharepoint_connector.capabilities
        
        assert ConnectorCapability.READ in caps
        assert ConnectorCapability.WRITE in caps
        assert ConnectorCapability.MODIFY in caps
        assert ConnectorCapability.DELETE in caps
        assert ConnectorCapability.SEARCH in caps
    
    @pytest.mark.asyncio
    async def test_read_site_not_connected(self, sharepoint_connector):
        """Test reading site without connection."""
        result = await sharepoint_connector.read("site", item_id="test_site")
        
        assert result.success is False


class TestMicrosoftOAuth:
    """Tests for Microsoft OAuth handler."""
    
    @pytest.mark.asyncio
    async def test_oauth_handler_initialization(self):
        """Test OAuth handler initializes correctly."""
        from core.auth.microsoft import MicrosoftOAuthHandler
        
        handler = MicrosoftOAuthHandler(
            client_id="test_client_id",
            client_secret="test_client_secret",
            tenant_id="test_tenant",
            scopes=["User.Read", "Files.Read.All"],
        )
        
        assert handler.client_id == "test_client_id"
        assert handler.tenant_id == "test_tenant"
        assert "User.Read" in handler.scopes
    
    def test_get_authorization_url(self):
        """Test authorization URL generation."""
        from core.auth.microsoft import MicrosoftOAuthHandler
        
        handler = MicrosoftOAuthHandler(
            client_id="test_client_id",
            client_secret="test_client_secret",
            tenant_id="common",
            redirect_uri="https://example.com/callback",
        )
        
        url = handler.get_authorization_url()
        
        assert "login.microsoftonline.com" in url
        assert "oauth2/v2.0/authorize" in url
        assert "test_client_id" in url