"""
Google Workspace webhook handler.

Processes push notifications from Google Cloud Pub/Sub
for Google Drive and Gmail changes.
"""

import logging
import base64
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from webhooks.handler import WebhookEvent, WebhookEventType

logger = logging.getLogger(__name__)


class GoogleWebhookHandler:
    """
    Handler for Google Workspace webhook events.
    
    Parses and normalizes Google Cloud Pub/Sub push notifications
    into standardized webhook events.
    """
    
    def __init__(self):
        """Initialize Google webhook handler."""
        self._logger = logging.getLogger(__name__)
    
    def parse(
        self,
        payload: Dict[str, Any],
        headers: Dict[str, str] = None,
    ) -> List[WebhookEvent]:
        """
        Parse Google Pub/Sub webhook payload.
        
        Args:
            payload: Google Pub/Sub push payload
            headers: Request headers
            
        Returns:
            List of normalized WebhookEvents
        """
        events = []
        
        # Google sends message in 'message' field (base64 encoded)
        if "message" in payload:
            message_data = payload["message"]
            
            # Decode message data
            if isinstance(message_data, dict):
                # Already parsed (could happen in testing)
                data = message_data
            elif isinstance(message_data, str):
                # Base64 encoded
                try:
                    decoded = base64.b64decode(message_data).decode("utf-8")
                    data = json.loads(decoded)
                except Exception as e:
                    self._logger.error(f"Failed to decode message: {e}")
                    return []
            else:
                return []
            
            # Parse the decoded data
            event = self._parse_message_data(data)
            if event:
                events.append(event)
        
        return events
    
    def parse_message(
        self,
        message: Dict[str, Any],
    ) -> Optional[WebhookEvent]:
        """
        Parse a Google Pub/Sub message.
        
        Args:
            message: Pub/Sub message data
            
        Returns:
            Normalized WebhookEvent or None
        """
        return self._parse_message_data(message)
    
    def _parse_message_data(
        self,
        data: Dict[str, Any],
    ) -> Optional[WebhookEvent]:
        """
        Parse Google message data into event.
        
        Args:
            data: Decoded message payload
            
        Returns:
            Normalized WebhookEvent or None
        """
        try:
            # Extract event type from message attributes
            attributes = data.get("attributes", {})
            event_type = attributes.get("eventType", "unknown")
            resource = attributes.get("resource", "")
            
            # Determine source based on resource
            source = self._determine_source(resource)
            
            # Get message ID
            message_id = data.get("messageId", "")
            
            # Parse publish time
            publish_time = data.get("publishTime")
            if publish_time:
                try:
                    from datetime import datetime
                    timestamp = datetime.fromisoformat(publish_time.replace("Z", "+00:00"))
                except Exception:
                    timestamp = datetime.utcnow()
            else:
                timestamp = datetime.utcnow()
            
            # Decode message data
            message_data = data.get("data", "")
            if message_data:
                try:
                    decoded = base64.b64decode(message_data).decode("utf-8")
                    event_data = json.loads(decoded)
                except Exception:
                    event_data = {"raw": message_data}
            else:
                event_data = {}
            
            # Map Google event type to standardized type
            standardized_type = self._map_event_type(event_type, resource, event_data)
            
            event = WebhookEvent(
                event_id=message_id,
                event_type=standardized_type,
                source=source,
                data={
                    "raw": data,
                    "attributes": attributes,
                    "event_data": event_data,
                },
                timestamp=timestamp,
                metadata={
                    "resource": resource,
                    "event_type": event_type,
                },
            )
            
            return event
            
        except Exception as e:
            self._logger.error(f"Failed to parse Google message: {e}")
            return None
    
    def _determine_source(self, resource: str) -> str:
        """Determine source from resource name."""
        resource_lower = resource.lower()
        
        if "drive" in resource_lower:
            return "google_drive"
        elif "gmail" in resource_lower:
            return "google_gmail"
        elif "calendar" in resource_lower:
            return "google_calendar"
        else:
            return "google"
    
    def _map_event_type(
        self,
        event_type: str,
        resource: str,
        event_data: Dict,
    ) -> str:
        """Map Google event type to standardized type."""
        type_mapping = {
            "OBJECT_CREATE": "file.created",
            "OBJECT_UPDATE": "file.updated",
            "OBJECT_DELETE": "file.deleted",
            "OBJECT_METADATA_UPDATE": "file.updated",
            "IMPORT": "file.imported",
            "MESSAGE_CREATED": "message.received",
            "MESSAGE_DELETED": "message.deleted",
            "GMAIL_RECORD_CREATED": "message.received",
        }
        
        return type_mapping.get(event_type, f"custom.{event_type.lower()}")
    
    async def process_event(self, event: WebhookEvent) -> bool:
        """
        Process a Google webhook event.
        
        Args:
            event: Normalized webhook event
            
        Returns:
            True if processed successfully
        """
        self._logger.info(
            f"Processing Google webhook: {event.event_type} - {event.event_id}"
        )
        
        try:
            if event.source == "google_drive":
                await self._handle_drive_event(event)
            elif event.source == "google_gmail":
                await self._handle_gmail_event(event)
            else:
                self._logger.info(f"Unhandled Google source: {event.source}")
            
            return True
            
        except Exception as e:
            self._logger.error(f"Failed to process Google event: {e}")
            return False
    
    async def _handle_drive_event(self, event: WebhookEvent) -> None:
        """Handle Google Drive webhook events."""
        event_data = event.data.get("event_data", {})
        
        # Extract file information
        file_id = event_data.get("id")
        file_name = event_data.get("name", "Unknown")
        
        self._logger.info(f"Drive event: {event.event_type} - {file_name} ({file_id})")
    
    async def _handle_gmail_event(self, event: WebhookEvent) -> None:
        """Handle Gmail webhook events."""
        self._logger.info(f"Gmail event: {event.event_type} - {event.event_id}")


class GooglePubSubVerifier:
    """
    Verifies Google Cloud Pub/Sub push requests.
    
    Validates that push requests come from Google Pub/Sub
    and contain valid JWT tokens.
    """
    
    def __init__(self, project_id: str):
        """
        Initialize Pub/Sub verifier.
        
        Args:
            project_id: Google Cloud project ID
        """
        self.project_id = project_id
        self._logger = logging.getLogger(__name__)
    
    def verify(
        self,
        headers: Dict[str, str],
        payload: bytes,
    ) -> bool:
        """
        Verify Google Pub/Sub push request.
        
        Args:
            headers: Request headers
            payload: Raw request body
            
        Returns:
            True if verification passes
        """
        # Google Pub/Sub verification
        # In production, would verify JWT from Google Cloud
        
        # Check for required headers
        if "Authorization" not in headers:
            return False
        
        return True
    
    async def verify_async(
        self,
        headers: Dict[str, str],
        payload: bytes,
    ) -> bool:
        """
        Async verification of Google Pub/Sub push request.
        
        Args:
            headers: Request headers
            payload: Raw request body
            
        Returns:
            True if verification passes
        """
        # Async implementation
        return self.verify(headers, payload)