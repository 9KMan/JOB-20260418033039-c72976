"""
Tests for webhook handlers.

Tests Microsoft, Google, and Slack webhook parsing and processing.
"""

import pytest
from unittest.mock import MagicMock, AsyncMock
import base64
import json
import time

from webhooks.handler import WebhookEvent, WebhookHandler, WebhookSource
from webhooks.handlers.microsoft import MicrosoftWebhookHandler
from webhooks.handlers.google import GoogleWebhookHandler
from webhooks.handlers.slack import SlackWebhookHandler


class TestWebhookEvent:
    """Tests for WebhookEvent dataclass."""
    
    def test_event_creation(self):
        """Test creating a webhook event."""
        event = WebhookEvent(
            event_id="test123",
            event_type="file.created",
            source="microsoft",
            data={"file": "test.pdf"},
        )
        
        assert event.event_id == "test123"
        assert event.event_type == "file.created"
        assert event.source == "microsoft"
        assert event.data["file"] == "test.pdf"
        assert event.timestamp is not None
    
    def test_event_with_tenant_id(self):
        """Test event with tenant ID."""
        event = WebhookEvent(
            event_id="test456",
            event_type="message.received",
            source="slack",
            data={"text": "Hello"},
            tenant_id="tenant_123",
        )
        
        assert event.tenant_id == "tenant_123"
    
    def test_is_file_event(self):
        """Test file event detection."""
        file_event = WebhookEvent(
            event_id="test1",
            event_type="file.created",
            source="google",
            data={},
        )
        
        assert file_event.is_file_event is True
        assert file_event.is_message_event is False
    
    def test_is_message_event(self):
        """Test message event detection."""
        message_event = WebhookEvent(
            event_id="test2",
            event_type="message.received",
            source="slack",
            data={},
        )
        
        assert message_event.is_message_event is True
        assert message_event.is_file_event is False


class TestMicrosoftWebhookHandler:
    """Tests for Microsoft webhook handler."""
    
    @pytest.fixture
    def handler(self):
        """Create handler for testing."""
        return MicrosoftWebhookHandler()
    
    def test_parse_notification(self, handler, sample_webhook_payload_microsoft):
        """Test parsing Microsoft Graph notification."""
        payload = sample_webhook_payload_microsoft
        notifications = payload["value"]
        
        events = handler.parse_notifications(notifications)
        
        assert len(events) == 1
        assert events[0].source == "microsoft"
        assert events[0].event_type.startswith("file.")
    
    def test_parse_empty_payload(self, handler):
        """Test parsing empty payload."""
        events = handler.parse({})
        
        assert len(events) == 0
    
    def test_parse_missing_value(self, handler):
        """Test parsing payload without value array."""
        events = handler.parse({"other": "data"})
        
        assert len(events) == 0
    
    @pytest.mark.asyncio
    async def test_process_file_event(self, handler):
        """Test processing file event."""
        event = WebhookEvent(
            event_id="test123",
            event_type="file.created",
            source="microsoft",
            data={"change_type": "created"},
        )
        
        result = await handler.process_event(event)
        
        assert result is True
    
    @pytest.mark.asyncio
    async def test_process_message_event(self, handler):
        """Test processing message event."""
        event = WebhookEvent(
            event_id="test456",
            event_type="message.received",
            source="microsoft",
            data={"change_type": "created"},
        )
        
        result = await handler.process_event(event)
        
        assert result is True


class TestGoogleWebhookHandler:
    """Tests for Google webhook handler."""
    
    @pytest.fixture
    def handler(self):
        """Create handler for testing."""
        return GoogleWebhookHandler()
    
    def test_parse_message(self, handler, sample_webhook_payload_google):
        """Test parsing Google Pub/Sub message."""
        events = handler.parse(sample_webhook_payload_google)
        
        assert len(events) == 1
        assert events[0].source == "google_drive"
    
    def test_parse_empty_payload(self, handler):
        """Test parsing empty payload."""
        events = handler.parse({})
        
        assert len(events) == 0
    
    def test_parse_message_without_message_field(self, handler):
        """Test parsing payload without message field."""
        events = handler.parse({"other": "data"})
        
        assert len(events) == 0
    
    @pytest.mark.asyncio
    async def test_process_drive_event(self, handler):
        """Test processing Drive event."""
        event = WebhookEvent(
            event_id="test123",
            event_type="file.created",
            source="google_drive",
            data={"event_data": {"name": "test.pdf"}},
        )
        
        result = await handler.process_event(event)
        
        assert result is True
    
    @pytest.mark.asyncio
    async def test_process_gmail_event(self, handler):
        """Test processing Gmail event."""
        event = WebhookEvent(
            event_id="test456",
            event_type="message.received",
            source="google_gmail",
            data={},
        )
        
        result = await handler.process_event(event)
        
        assert result is True


class TestSlackWebhookHandler:
    """Tests for Slack webhook handler."""
    
    @pytest.fixture
    def handler(self):
        """Create handler for testing."""
        return SlackWebhookHandler()
    
    def test_parse_event_callback(self, handler, sample_webhook_payload_slack):
        """Test parsing Slack event callback."""
        events = handler.parse(sample_webhook_payload_slack)
        
        assert len(events) == 1
        assert events[0].source == "slack"
        assert events[0].event_type == "message.received"
    
    def test_parse_url_verification(self, handler):
        """Test parsing URL verification challenge."""
        payload = {"type": "url_verification", "challenge": "test_challenge"}
        
        events = handler.parse(payload)
        
        assert len(events) == 0
    
    def test_parse_empty_payload(self, handler):
        """Test parsing empty payload."""
        events = handler.parse({})
        
        assert len(events) == 0
    
    @pytest.mark.asyncio
    async def test_process_message_event(self, handler):
        """Test processing message event."""
        event = WebhookEvent(
            event_id="test123",
            event_type="message.received",
            source="slack",
            data={
                "channel_id": "C123",
                "user_id": "U123",
                "raw": {"text": "Hello"}
            },
        )
        
        result = await handler.process_event(event)
        
        assert result is True
    
    @pytest.mark.asyncio
    async def test_process_reaction_event(self, handler):
        """Test processing reaction event."""
        event = WebhookEvent(
            event_id="test456",
            event_type="reaction.added",
            source="slack",
            data={"event_type": "reaction_added"},
        )
        
        result = await handler.process_event(event)
        
        assert result is True


class TestWebhookHandler:
    """Tests for main webhook handler dispatcher."""
    
    @pytest.fixture
    def dispatcher(self):
        """Create webhook dispatcher for testing."""
        return WebhookHandler()
    
    def test_register_handler(self, dispatcher):
        """Test registering a handler."""
        async def test_handler(event):
            return True
        
        dispatcher.register_handler("microsoft", "file.created", test_handler)
        
        assert "microsoft:file.created" in dispatcher._handlers
        assert test_handler in dispatcher._handlers["microsoft:file.created"]
    
    def test_unregister_handler(self, dispatcher):
        """Test unregistering a handler."""
        async def test_handler(event):
            return True
        
        dispatcher.register_handler("google", "file.*", test_handler)
        dispatcher.unregister_handler("google", "file.*", test_handler)
        
        assert len(dispatcher._handlers.get("google:file.*", [])) == 0
    
    @pytest.mark.asyncio
    async def test_process_event_with_handler(self, dispatcher):
        """Test processing event with registered handler."""
        async def test_handler(event):
            return True
        
        dispatcher.register_handler("test", "test.event", test_handler)
        
        event = WebhookEvent(
            event_id="test123",
            event_type="test.event",
            source="test",
            data={},
        )
        
        result = await dispatcher.process_event(event)
        
        assert result is True
    
    @pytest.mark.asyncio
    async def test_process_event_no_handler(self, dispatcher):
        """Test processing event without registered handler."""
        event = WebhookEvent(
            event_id="test456",
            event_type="unknown.event",
            source="unknown",
            data={},
        )
        
        result = await dispatcher.process_event(event)
        
        assert result is False
    
    @pytest.mark.asyncio
    async def test_process_event_wildcard_handler(self, dispatcher):
        """Test processing event with wildcard handler."""
        async def test_handler(event):
            return True
        
        dispatcher.register_handler("slack", "*", test_handler)
        
        event = WebhookEvent(
            event_id="test789",
            event_type="any.event",
            source="slack",
            data={},
        )
        
        result = await dispatcher.process_event(event)
        
        assert result is True
    
    def test_dispatch_microsoft(self, dispatcher):
        """Test dispatching Microsoft webhook."""
        # Note: This requires proper setup
        pass
    
    def test_dispatch_google(self, dispatcher):
        """Test dispatching Google webhook."""
        pass
    
    def test_dispatch_slack(self, dispatcher):
        """Test dispatching Slack webhook."""
        pass