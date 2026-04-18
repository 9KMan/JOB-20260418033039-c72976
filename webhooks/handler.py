"""
Webhook dispatcher and event handling.

Central webhook processing with routing to service-specific handlers.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


class WebhookSource(str, Enum):
    """Webhook source services."""
    
    MICROSOFT = "microsoft"
    GOOGLE = "google"
    SLACK = "slack"
    SALESFORCE = "salesforce"
    HUBSPOT = "hubspot"
    SAP = "sap"
    UNKNOWN = "unknown"


class WebhookEventType(str, Enum):
    """Standardized webhook event types."""
    
    FILE_CREATED = "file.created"
    FILE_UPDATED = "file.updated"
    FILE_DELETED = "file.deleted"
    MESSAGE_RECEIVED = "message.received"
    MESSAGE_SENT = "message.sent"
    CALENDAR_EVENT_CREATED = "calendar.event.created"
    CALENDAR_EVENT_UPDATED = "calendar.event.updated"
    CALENDAR_EVENT_DELETED = "calendar.event.deleted"
    CONTACT_CREATED = "contact.created"
    CONTACT_UPDATED = "contact.updated"
    OPPORTUNITY_UPDATED = "opportunity.updated"
    CUSTOM = "custom"


@dataclass
class WebhookEvent:
    """
    Standardized webhook event structure.
    
    All incoming webhook events from various services are
    normalized into this format for consistent processing.
    """
    
    event_id: str
    event_type: str
    source: str
    data: Dict[str, Any]
    timestamp: Optional[datetime] = None
    tenant_id: Optional[str] = None
    connector_id: Optional[str] = None
    correlation_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        """Set default timestamp if not provided."""
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()
    
    @property
    def is_file_event(self) -> bool:
        """Check if event is file-related."""
        return self.event_type.startswith("file.")
    
    @property
    def is_message_event(self) -> bool:
        """Check if event is message-related."""
        return self.event_type.startswith("message.")


class WebhookHandler:
    """
    Central webhook dispatcher.
    
    Routes incoming webhook events to the appropriate
    service-specific handlers for processing.
    """
    
    def __init__(self):
        """Initialize webhook handler with registered handlers."""
        self._handlers: Dict[str, List[Callable]] = {}
        self._logger = logging.getLogger(__name__)
    
    def register_handler(
        self,
        source: str,
        event_type: str,
        handler: Callable,
    ) -> None:
        """
        Register a handler for a specific event type.
        
        Args:
            source: Webhook source (microsoft, google, slack)
            event_type: Event type pattern (can use * for wildcard)
            handler: Async function to handle the event
        """
        key = f"{source}:{event_type}"
        if key not in self._handlers:
            self._handlers[key] = []
        self._handlers[key].append(handler)
        self._logger.info(f"Registered webhook handler for {key}")
    
    def unregister_handler(
        self,
        source: str,
        event_type: str,
        handler: Callable,
    ) -> None:
        """Unregister a webhook handler."""
        key = f"{source}:{event_type}"
        if key in self._handlers:
            self._handlers[key] = [h for h in self._handlers[key] if h != handler]
    
    async def process_event(self, event: WebhookEvent) -> bool:
        """
        Process a webhook event.
        
        Routes to all registered handlers for the event.
        
        Args:
            event: WebhookEvent to process
            
        Returns:
            True if any handler processed the event
        """
        handlers_found = []
        
        # Find exact match
        key = f"{event.source}:{event.event_type}"
        if key in self._handlers:
            handlers_found.extend(self._handlers[key])
        
        # Find wildcard matches
        wildcard_key = f"{event.source}:*"
        if wildcard_key in self._handlers:
            handlers_found.extend(self._handlers[wildcard_key])
        
        if not handlers_found:
            self._logger.warning(f"No handlers found for {event.source}:{event.event_type}")
            return False
        
        # Execute all handlers
        results = []
        for handler in handlers_found:
            try:
                result = await handler(event)
                results.append(result)
                self._logger.info(f"Handler {handler.__name__} processed event {event.event_id}")
            except Exception as e:
                self._logger.error(f"Handler {handler.__name__} failed: {e}")
                results.append(False)
        
        return any(results)
    
    async def dispatch(
        self,
        source: str,
        payload: Dict[str, Any],
        headers: Dict[str, str] = None,
    ) -> List[WebhookEvent]:
        """
        Dispatch incoming webhook to appropriate event handlers.
        
        Args:
            source: Webhook source
            payload: Raw webhook payload
            headers: Request headers
            
        Returns:
            List of parsed WebhookEvents
        """
        headers = headers or {}
        
        # Route to source-specific parser
        if source == WebhookSource.MICROSOFT.value:
            from webhooks.handlers.microsoft import MicrosoftWebhookHandler
            parser = MicrosoftWebhookHandler()
        elif source == WebhookSource.GOOGLE.value:
            from webhooks.handlers.google import GoogleWebhookHandler
            parser = GoogleWebhookHandler()
        elif source == WebhookSource.SLACK.value:
            from webhooks.handlers.slack import SlackWebhookHandler
            parser = SlackWebhookHandler()
        else:
            self._logger.warning(f"No parser for source: {source}")
            return []
        
        # Parse events from payload
        events = parser.parse(payload, headers)
        
        # Process each event
        for event in events:
            await self.process_event(event)
        
        return events


class WebhookDeliveryTracker:
    """
    Tracks webhook delivery attempts and retries.
    
    Stores delivery status and handles retry logic
    for failed deliveries.
    """
    
    def __init__(self, max_retries: int = 3, retry_delay: int = 60):
        """
        Initialize delivery tracker.
        
        Args:
            max_retries: Maximum delivery attempts
            retry_delay: Seconds between retries
        """
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self._logger = logging.getLogger(__name__)
    
    async def record_delivery(
        self,
        event: WebhookEvent,
        success: bool,
        response_status: int = None,
        error_message: str = None,
    ) -> None:
        """
        Record a delivery attempt.
        
        Args:
            event: WebhookEvent that was delivered
            success: Whether delivery succeeded
            response_status: HTTP response status code
            error_message: Error message if failed
        """
        # In production, would store in database
        self._logger.info(
            f"Webhook delivery {'succeeded' if success else 'failed'}: "
            f"{event.event_id} - {error_message or 'OK'}"
        )
        
        if not success:
            # Schedule retry if under max attempts
            attempts = event.metadata.get("attempts", 0)
            if attempts < self.max_retries:
                next_retry = datetime.utcnow().timestamp() + self.retry_delay
                self._logger.info(f"Scheduling retry for {event.event_id} at {next_retry}")
    
    async def get_pending_deliveries(self, limit: int = 100) -> List[WebhookEvent]:
        """
        Get pending webhook deliveries for retry.
        
        Args:
            limit: Maximum number to return
            
        Returns:
            List of pending WebhookEvents
        """
        # In production, would query database
        return []


# Global webhook handler instance
_webhook_handler: Optional[WebhookHandler] = None


def get_webhook_handler() -> WebhookHandler:
    """Get global webhook handler instance."""
    global _webhook_handler
    if _webhook_handler is None:
        _webhook_handler = WebhookHandler()
    return _webhook_handler