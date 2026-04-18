"""
Tests for Slack connector functionality.

Tests Slack connector and OAuth handler implementations.
"""

import pytest
from unittest.mock import MagicMock, AsyncMock, patch
import httpx

from connectors.slack.client import SlackConnector
from connectors.base import ConnectorResult, ConnectorCapability


class TestSlackConnector:
    """Tests for Slack connector."""
    
    @pytest.fixture
    def slack_connector(self, mock_tenant_id, mock_credentials):
        """Create Slack connector for testing."""
        return SlackConnector(
            tenant_id=mock_tenant_id,
            credentials=mock_credentials,
        )
    
    def test_connector_type(self, slack_connector):
        """Test connector type identification."""
        assert "slack" in slack_connector.connector_type.lower()
    
    def test_capabilities(self, slack_connector):
        """Test connector capabilities."""
        caps = slack_connector.capabilities
        
        assert ConnectorCapability.READ in caps
        assert ConnectorCapability.WRITE in caps
        assert ConnectorCapability.WEBHOOK in caps
        assert ConnectorCapability.DELETE not in caps
    
    @pytest.mark.asyncio
    async def test_connect_success(self, slack_connector):
        """Test successful connection."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "ok": True,
            "team_id": "test_team",
            "user": "test_user"
        }
        
        with patch.object(httpx.AsyncClient, '__init__', return_value=None):
            with patch.object(httpx.AsyncClient, 'get', return_value=mock_response):
                result = await slack_connector.connect()
                
                assert result.success is True
                assert result.data["team"] == "test_team"
    
    @pytest.mark.asyncio
    async def test_connect_auth_failure(self, slack_connector):
        """Test connection with auth failure."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"ok": False, "error": "invalid_auth"}
        
        with patch.object(httpx.AsyncClient, '__init__', return_value=None):
            with patch.object(httpx.AsyncClient, 'get', return_value=mock_response):
                result = await slack_connector.connect()
                
                assert result.success is False
                assert "invalid_auth" in result.error.lower()
    
    @pytest.mark.asyncio
    async def test_list_channels_not_connected(self, slack_connector):
        """Test listing channels without connection."""
        result = await slack_connector.read("channels")
        
        assert result.success is False
    
    @pytest.mark.asyncio
    async def test_send_message_not_connected(self, slack_connector):
        """Test sending message without connection."""
        result = await slack_connector.write(
            "message",
            data={"text": "Hello"},
            channel_id="test_channel"
        )
        
        assert result.success is False


class TestSlackOAuth:
    """Tests for Slack OAuth handler."""
    
    @pytest.mark.asyncio
    async def test_oauth_handler_initialization(self):
        """Test OAuth handler initializes correctly."""
        from core.auth.slack import SlackOAuthHandler
        
        handler = SlackOAuthHandler(
            client_id="test_client_id",
            client_secret="test_client_secret",
            signing_secret="test_signing_secret",
            scopes=["channels:read", "chat:write"],
        )
        
        assert handler.client_id == "test_client_id"
        assert handler.signing_secret == "test_signing_secret"
        assert "channels:read" in handler.scopes
    
    def test_get_authorization_url(self):
        """Test authorization URL generation."""
        from core.auth.slack import SlackOAuthHandler
        
        handler = SlackOAuthHandler(
            client_id="test_client_id",
            client_secret="test_client_secret",
            redirect_uri="https://example.com/callback",
        )
        
        url = handler.get_authorization_url(state="test_state")
        
        assert "slack.com" in url
        assert "oauth/v2/authorize" in url
        assert "test_client_id" in url


class TestSlackWebhookVerifier:
    """Tests for Slack webhook signature verifier."""
    
    def test_verifier_initialization(self):
        """Test webhook verifier initializes."""
        from core.auth.slack import SlackWebhookVerifier
        
        verifier = SlackWebhookVerifier(signing_secret="test_secret")
        
        assert verifier.signing_secret == "test_secret"
    
    def test_verify_valid_signature(self):
        """Test verification with valid signature."""
        from core.auth.slack import SlackWebhookVerifier
        import hmac
        import hashlib
        import time
        
        signing_secret = "test_signing_secret"
        verifier = SlackWebhookVerifier(signing_secret=signing_secret)
        
        timestamp = str(int(time.time()))
        body = '{"type": "event_callback"}'
        
        # Create valid signature
        base_string = f"v0:{timestamp}:{body}"
        signature = "v0=" + hmac.new(
            signing_secret.encode(),
            base_string.encode(),
            hashlib.sha256
        ).hexdigest()
        
        result = verifier.verify(timestamp, body, signature)
        
        assert result is True
    
    def test_verify_invalid_signature(self):
        """Test verification with invalid signature."""
        from core.auth.slack import SlackWebhookVerifier
        import time
        
        verifier = SlackWebhookVerifier(signing_secret="test_signing_secret")
        
        timestamp = str(int(time.time()))
        body = '{"type": "event_callback"}'
        
        result = verifier.verify(timestamp, body, "v0=invalid_signature_here")
        
        assert result is False
    
    def test_verify_old_timestamp(self):
        """Test verification rejects old timestamps."""
        from core.auth.slack import SlackWebhookVerifier
        import time
        
        verifier = SlackWebhookVerifier(signing_secret="test_signing_secret")
        
        # Timestamp from 10 minutes ago
        old_timestamp = str(int(time.time()) - 600)
        body = '{"type": "event_callback"}'
        
        result = verifier.verify(old_timestamp, body, "v0=test")
        
        assert result is False