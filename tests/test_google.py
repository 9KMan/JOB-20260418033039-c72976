"""
Tests for Google connector functionality.

Tests Google Drive and Gmail connector implementations.
"""

import pytest
from unittest.mock import MagicMock, AsyncMock, patch
import httpx

from connectors.google.drive import GoogleDriveConnector
from connectors.google.gmail import GmailConnector
from connectors.base import ConnectorResult, ConnectorCapability


class TestGoogleDriveConnector:
    """Tests for Google Drive connector."""
    
    @pytest.fixture
    def drive_connector(self, mock_tenant_id, mock_credentials):
        """Create Google Drive connector for testing."""
        return GoogleDriveConnector(
            tenant_id=mock_tenant_id,
            credentials=mock_credentials,
        )
    
    def test_connector_type(self, drive_connector):
        """Test connector type identification."""
        assert "drive" in drive_connector.connector_type.lower()
    
    def test_capabilities(self, drive_connector):
        """Test connector capabilities."""
        caps = drive_connector.capabilities
        
        assert ConnectorCapability.READ in caps
        assert ConnectorCapability.WRITE in caps
        assert ConnectorCapability.MODIFY in caps
        assert ConnectorCapability.DELETE in caps
        assert ConnectorCapability.SEARCH in caps
    
    @pytest.mark.asyncio
    async def test_connect_success(self, drive_connector):
        """Test successful connection."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"user": {"emailAddress": "test@example.com"}}
        
        with patch.object(httpx.AsyncClient, '__init__', return_value=None):
            with patch.object(httpx.AsyncClient, 'get', return_value=mock_response):
                result = await drive_connector.connect()
                
                assert result.success is True
    
    @pytest.mark.asyncio
    async def test_read_file_not_connected(self, drive_connector):
        """Test reading file without connection."""
        result = await drive_connector.read("file", file_id="test123")
        
        assert result.success is False
        assert "not connected" in result.error.lower()
    
    @pytest.mark.asyncio
    async def test_write_file_not_connected(self, drive_connector):
        """Test writing file without connection."""
        result = await drive_connector.write("file", data=b"test content")
        
        assert result.success is False
    
    @pytest.mark.asyncio
    async def test_search_not_connected(self, drive_connector):
        """Test searching without connection."""
        result = await drive_connector.search("test query")
        
        assert result.success is False


class TestGmailConnector:
    """Tests for Gmail connector."""
    
    @pytest.fixture
    def gmail_connector(self, mock_tenant_id, mock_credentials):
        """Create Gmail connector for testing."""
        return GmailConnector(
            tenant_id=mock_tenant_id,
            credentials=mock_credentials,
        )
    
    def test_connector_type(self, gmail_connector):
        """Test connector type identification."""
        assert "gmail" in gmail_connector.connector_type.lower()
    
    def test_capabilities(self, gmail_connector):
        """Test connector capabilities."""
        caps = gmail_connector.capabilities
        
        assert ConnectorCapability.READ in caps
        assert ConnectorCapability.WRITE in caps
        assert ConnectorCapability.DELETE not in caps
    
    @pytest.mark.asyncio
    async def test_read_message_not_connected(self, gmail_connector):
        """Test reading message without connection."""
        result = await gmail_connector.read("message", message_id="test123")
        
        assert result.success is False
    
    @pytest.mark.asyncio
    async def test_write_message_not_connected(self, gmail_connector):
        """Test sending message without connection."""
        result = await gmail_connector.write(
            "message",
            data={
                "to": "test@example.com",
                "subject": "Test Email",
                "body": "This is a test"
            }
        )
        
        assert result.success is False
    
    @pytest.mark.asyncio
    async def test_list_labels_not_connected(self, gmail_connector):
        """Test listing labels without connection."""
        result = await gmail_connector.list_labels()
        
        assert result.success is False


class TestGoogleOAuth:
    """Tests for Google OAuth handler."""
    
    @pytest.mark.asyncio
    async def test_oauth_handler_initialization(self):
        """Test OAuth handler initializes correctly."""
        from core.auth.google import GoogleOAuthHandler
        
        handler = GoogleOAuthHandler(
            client_id="test_client_id",
            client_secret="test_client_secret",
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
        )
        
        assert handler.client_id == "test_client_id"
        assert "drive" in handler.scopes[0]
    
    def test_get_authorization_url(self):
        """Test authorization URL generation."""
        from core.auth.google import GoogleOAuthHandler
        
        handler = GoogleOAuthHandler(
            client_id="test_client_id",
            client_secret="test_client_secret",
            redirect_uri="https://example.com/callback",
        )
        
        url = handler.get_authorization_url(state="test_state")
        
        assert "accounts.google.com" in url
        assert "oauth2/v2/auth" in url
        assert "test_client_id" in url
        assert "test_state" in url


class TestGoogleServiceAccount:
    """Tests for Google service account handler."""
    
    @pytest.mark.asyncio
    async def test_service_account_initialization(self):
        """Test service account handler initializes."""
        from core.auth.google import GoogleServiceAccountHandler
        
        handler = GoogleServiceAccountHandler(
            service_account_key_path="/path/to/key.json",
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
        )
        
        assert handler.service_account_key_path == "/path/to/key.json"
        assert len(handler.scopes) > 0