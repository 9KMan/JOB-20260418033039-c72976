"""
Microsoft Graph webhook handler.

Processes change notifications from Microsoft Graph API
for OneDrive, Outlook, SharePoint, and Teams.
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from webhooks.handler import WebhookEvent, WebhookEventType

logger = logging.getLogger(__name__)


class MicrosoftWebhookHandler:
    """
    Handler for Microsoft Graph webhook events.
    
    Parses and normalizes Microsoft Graph change notifications
    into standardized webhook events.
    """
    
    RESOURCE_TYPE_MAP = {
        "me/drive": "file",
        "me/drive/root": "folder",
        "me/messages": "message",
        "me/events": "calendar_event",
        "sites": "site",
        "lists": "list",
    }
    
    def __init__(self):
        """Initialize Microsoft webhook handler."""
        self._logger = logging.getLogger(__name__)
    
    def parse(
        self,
        payload: Dict[str, Any],
        headers: Dict[str, str] = None,
    ) -> List[WebhookEvent]:
        """
        Parse Microsoft Graph webhook payload.
        
        Args:
            payload: Microsoft Graph notification payload
            headers: Request headers
            
        Returns:
            List of normalized WebhookEvents
        """
        events = []
        
        # Microsoft Graph sends notifications in 'value' array
        if "value" in payload:
            for notification in payload["value"]:
                event = self._parse_notification(notification)
                if event:
                    events.append(event)
        
        return events
    
    def parse_notifications(
        self,
        notifications: List[Dict],
    ) -> List[WebhookEvent]:
        """
        Parse Microsoft Graph notifications array.
        
        Args:
            notifications: List of notifications from Microsoft Graph
            
        Returns:
            List of normalized WebhookEvents
        """
        events = []
        
        for notification in notifications:
            event = self._parse_notification(notification)
            if event:
                events.append(event)
        
        return events
    
    def _parse_notification(
        self,
        notification: Dict[str, Any],
    ) -> Optional[WebhookEvent]:
        """
        Parse a single Microsoft Graph notification.
        
        Args:
            notification: Microsoft Graph notification object
            
        Returns:
            Normalized WebhookEvent or None
        """
        try:
            # Extract notification data
            resource = notification.get("resource", "")
            change_type = notification.get("changeType", "")
            client_state = notification.get("clientState", "")
            subscription_id = notification.get("subscriptionId", "")
            expiration_datetime = notification.get("subscriptionExpirationDateTime", "")
            
            # Parse resource URL to determine type
            resource_type = self._determine_resource_type(resource)
            
            # Determine event type
            event_type = self._map_change_type_to_event(change_type, resource_type)
            
            # Extract resource ID from URL
            resource_id = self._extract_resource_id(resource)
            
            # Handle Microsoft specific data
            data = {
                "raw": notification,
                "resource": resource,
                "change_type": change_type,
                "subscription_id": subscription_id,
                "expiration_datetime": expiration_datetime,
                "tenant_id": notification.get("tenantId"),
            }
            
            # For OneDrive file changes, include file info
            if "driveItem" in notification:
                data["file_info"] = notification["driveItem"]
            
            event = WebhookEvent(
                event_id=f"{subscription_id}:{resource_id}",
                event_type=event_type,
                source="microsoft",
                data=data,
                timestamp=datetime.utcnow(),
                metadata={
                    "client_state": client_state,
                    "subscription_id": subscription_id,
                },
            )
            
            return event
            
        except Exception as e:
            self._logger.error(f"Failed to parse Microsoft notification: {e}")
            return None
    
    def _determine_resource_type(self, resource: str) -> str:
        """Determine resource type from resource URL."""
        resource_lower = resource.lower()
        
        if "/drive/root" in resource_lower or "/drive/items/" in resource_lower:
            return "file"
        elif "/drive/" in resource_lower:
            return "drive"
        elif "/messages" in resource_lower:
            return "message"
        elif "/events" in resource_lower:
            return "calendar_event"
        elif "/sites/" in resource_lower:
            return "site"
        elif "/lists/" in resource_lower:
            return "list"
        else:
            return "unknown"
    
    def _map_change_type_to_event(
        self,
        change_type: str,
        resource_type: str,
    ) -> str:
        """Map Microsoft change type to standardized event type."""
        change_map = {
            "created": "created",
            "updated": "updated",
            "deleted": "deleted",
        }
        
        suffix = change_map.get(change_type, "updated")
        
        type_map = {
            "file": f"file.{suffix}",
            "message": f"message.{suffix}",
            "calendar_event": f"calendar.event.{suffix}",
            "site": f"site.{suffix}",
            "list": f"list.{suffix}",
        }
        
        return type_map.get(resource_type, f"{resource_type}.{suffix}")
    
    def _extract_resource_id(self, resource: str) -> str:
        """Extract resource ID from resource URL."""
        # Microsoft Graph URLs like:
        # /me/drive/items/{id}
        # /me/messages/{id}
        # /sites/{site-id}/drive/items/{id}
        
        parts = resource.rstrip("/").split("/")
        
        if parts:
            return parts[-1]
        
        return resource
    
    async def process_event(self, event: WebhookEvent) -> bool:
        """
        Process a Microsoft webhook event.
        
        Args:
            event: Normalized webhook event
            
        Returns:
            True if processed successfully
        """
        self._logger.info(
            f"Processing Microsoft webhook: {event.event_type} - {event.event_id}"
        )
        
        try:
            # Route based on event type
            if event.event_type.startswith("file."):
                await self._handle_file_event(event)
            elif event.event_type.startswith("message."):
                await self._handle_message_event(event)
            elif event.event_type.startswith("calendar."):
                await self._handle_calendar_event(event)
            else:
                self._logger.info(f"Unhandled Microsoft event type: {event.event_type}")
            
            return True
            
        except Exception as e:
            self._logger.error(f"Failed to process Microsoft event: {e}")
            return False
    
    async def _handle_file_event(self, event: WebhookEvent) -> None:
        """Handle file-related webhook events."""
        change_type = event.data.get("change_type")
        
        if change_type == "created":
            self._logger.info(f"File created: {event.event_id}")
        elif change_type == "updated":
            self._logger.info(f"File updated: {event.event_id}")
        elif change_type == "deleted":
            self._logger.info(f"File deleted: {event.event_id}")
    
    async def _handle_message_event(self, event: WebhookEvent) -> None:
        """Handle email message webhook events."""
        self._logger.info(f"Email event: {event.event_type} - {event.event_id}")
    
    async def _handle_calendar_event(self, event: WebhookEvent) -> None:
        """Handle calendar event webhook events."""
        self._logger.info(f"Calendar event: {event.event_type} - {event.event_id}")


class MicrosoftSubscriptionManager:
    """
    Manages Microsoft Graph webhook subscriptions.
    
    Provides methods to create, renew, and delete subscriptions
    for various Microsoft Graph resources.
    """
    
    GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"
    
    def __init__(self, access_token: str):
        """
        Initialize subscription manager.
        
        Args:
            access_token: Microsoft Graph access token
        """
        self.access_token = access_token
        self._logger = logging.getLogger(__name__)
    
    async def create_subscription(
        self,
        resource: str,
        notification_url: str,
        expiration_datetime: datetime,
        client_state: str = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Create a new webhook subscription.
        
        Args:
            resource: Graph resource to monitor (e.g., 'me/messages')
            notification_url: URL to receive notifications
            expiration_datetime: When subscription expires
            client_state: Optional state for validation
            
        Returns:
            Subscription details or None on failure
        """
        import httpx
        
        url = f"{self.GRAPH_BASE_URL}/subscriptions"
        
        payload = {
            "changeType": "created,updated,deleted",
            "notificationUrl": notification_url,
            "resource": resource,
            "expirationDateTime": expiration_datetime.isoformat(),
        }
        
        if client_state:
            payload["clientState"] = client_state
        
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(url, json=payload, headers=headers)
                
                if response.status_code == 201:
                    return response.json()
                else:
                    self._logger.error(f"Failed to create subscription: {response.status_code}")
                    return None
                    
        except Exception as e:
            self._logger.error(f"Error creating subscription: {e}")
            return None
    
    async def renew_subscription(
        self,
        subscription_id: str,
        expiration_datetime: datetime,
    ) -> bool:
        """
        Renew an existing subscription.
        
        Args:
            subscription_id: ID of subscription to renew
            expiration_datetime: New expiration time
            
        Returns:
            True if successful
        """
        import httpx
        
        url = f"{self.GRAPH_BASE_URL}/subscriptions/{subscription_id}"
        
        payload = {
            "expirationDateTime": expiration_datetime.isoformat(),
        }
        
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(url, json=payload, headers=headers)
                
                return response.status_code == 200
                
        except Exception as e:
            self._logger.error(f"Error renewing subscription: {e}")
            return False
    
    async def delete_subscription(self, subscription_id: str) -> bool:
        """
        Delete a subscription.
        
        Args:
            subscription_id: ID of subscription to delete
            
        Returns:
            True if successful
        """
        import httpx
        
        url = f"{self.GRAPH_BASE_URL}/subscriptions/{subscription_id}"
        
        headers = {
            "Authorization": f"Bearer {self.access_token}",
        }
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.delete(url, headers=headers)
                
                return response.status_code == 204
                
        except Exception as e:
            self._logger.error(f"Error deleting subscription: {e}")
            return False
    
    async def list_subscriptions(self) -> List[Dict[str, Any]]:
        """
        List all active subscriptions.
        
        Returns:
            List of subscription details
        """
        import httpx
        
        url = f"{self.GRAPH_BASE_URL}/subscriptions"
        
        headers = {
            "Authorization": f"Bearer {self.access_token}",
        }
        
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, headers=headers)
                
                if response.status_code == 200:
                    data = response.json()
                    return data.get("value", [])
                else:
                    return []
                    
        except Exception as e:
            self._logger.error(f"Error listing subscriptions: {e}")
            return []