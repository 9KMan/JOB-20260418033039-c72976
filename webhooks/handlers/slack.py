"""
Slack webhook handler.

Processes event callbacks and interactive payloads from Slack.
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from webhooks.handler import WebhookEvent

logger = logging.getLogger(__name__)


class SlackWebhookHandler:
    """
    Handler for Slack webhook events.
    
    Parses and normalizes Slack event callbacks and
    interactive payloads into standardized webhook events.
    """
    
    EVENT_TYPE_MAP = {
        "message": "message.received",
        "reaction_added": "reaction.added",
        "reaction_removed": "reaction.removed",
        "file_shared": "file.shared",
        "file_public": "file.public",
        "channel_created": "channel.created",
        "channel_deleted": "channel.deleted",
        "channel_rename": "channel.renamed",
        "channel_history_changed": "channel.history_changed",
        "emoji_changed": "emoji.changed",
        "team_join": "team.join",
        "user_change": "user.change",
    }
    
    def __init__(self):
        """Initialize Slack webhook handler."""
        self._logger = logging.getLogger(__name__)
    
    def parse(
        self,
        payload: Dict[str, Any],
        headers: Dict[str, str] = None,
    ) -> List[WebhookEvent]:
        """
        Parse Slack webhook payload.
        
        Args:
            payload: Slack webhook payload
            headers: Request headers
            
        Returns:
            List of normalized WebhookEvents
        """
        events = []
        
        # Handle URL verification challenge
        if payload.get("type") == "url_verification":
            return []
        
        # Handle Events API
        if "event" in payload:
            event_data = payload["event"]
            event_type = event_data.get("type", "")
            
            event = self._parse_event(event_data)
            if event:
                events.append(event)
        
        # Handle batch events (for challenge responses)
        if "challenge" in payload:
            # URL verification challenge
            return []
        
        return events
    
    def parse_event(
        self,
        event_data: Dict[str, Any],
    ) -> Optional[WebhookEvent]:
        """
        Parse a Slack event into normalized format.
        
        Args:
            event_data: Slack event data
            
        Returns:
            Normalized WebhookEvent or None
        """
        return self._parse_event(event_data)
    
    def _parse_event(
        self,
        event_data: Dict[str, Any],
    ) -> Optional[WebhookEvent]:
        """
        Parse Slack event into standardized format.
        
        Args:
            event_data: Raw Slack event
            
        Returns:
            Normalized WebhookEvent or None
        """
        try:
            event_type = event_data.get("type", "")
            
            # Map to standardized event type
            standardized_type = self.EVENT_TYPE_MAP.get(event_type, f"slack.{event_type}")
            
            # Extract team and user info
            team_id = event_data.get("team", "")
            user_id = event_data.get("user", "")
            
            # Extract channel info if present
            channel_id = event_data.get("channel", "")
            
            # Extract timestamp
            event_time = event_data.get("event_ts", event_data.get("ts", ""))
            
            event = WebhookEvent(
                event_id=f"{team_id}:{event_time}" if event_time else team_id,
                event_type=standardized_type,
                source="slack",
                data={
                    "raw": event_data,
                    "event_type": event_type,
                    "team_id": team_id,
                    "user_id": user_id,
                    "channel_id": channel_id,
                },
                timestamp=datetime.fromtimestamp(float(event_time)) if event_time else datetime.utcnow(),
                metadata={
                    "team_id": team_id,
                    "user_id": user_id,
                },
            )
            
            return event
            
        except Exception as e:
            self._logger.error(f"Failed to parse Slack event: {e}")
            return None
    
    async def process_event(self, event: WebhookEvent) -> bool:
        """
        Process a Slack webhook event.
        
        Args:
            event: Normalized webhook event
            
        Returns:
            True if processed successfully
        """
        self._logger.info(
            f"Processing Slack webhook: {event.event_type} - {event.event_id}"
        )
        
        try:
            event_type = event.data.get("event_type", "")
            
            if event_type == "message":
                await self._handle_message_event(event)
            elif event_type.startswith("reaction"):
                await self._handle_reaction_event(event)
            elif event_type.startswith("file"):
                await self._handle_file_event(event)
            elif event_type.startswith("channel"):
                await self._handle_channel_event(event)
            else:
                self._logger.info(f"Unhandled Slack event type: {event_type}")
            
            return True
            
        except Exception as e:
            self._logger.error(f"Failed to process Slack event: {e}")
            return False
    
    async def _handle_message_event(self, event: WebhookEvent) -> None:
        """Handle message events."""
        data = event.data
        channel_id = data.get("channel_id", "")
        user_id = data.get("user_id", "")
        text = data.get("raw", {}).get("text", "")
        
        self._logger.info(f"Slack message in {channel_id} from {user_id}: {text[:50]}...")
    
    async def _handle_reaction_event(self, event: WebhookEvent) -> None:
        """Handle reaction events."""
        data = event.data
        user_id = data.get("user_id", "")
        item = data.get("raw", {}).get("item", {})
        
        self._logger.info(f"Slack reaction by {user_id} on {item.get('type')}")
    
    async def _handle_file_event(self, event: WebhookEvent) -> None:
        """Handle file-related events."""
        self._logger.info(f"Slack file event: {event.event_type}")
    
    async def _handle_channel_event(self, event: WebhookEvent) -> None:
        """Handle channel-related events."""
        self._logger.info(f"Slack channel event: {event.event_type}")
    
    async def process_interactive_payload(
        self,
        payload: Dict[str, Any],
    ) -> bool:
        """
        Process Slack interactive payload (button clicks, etc.).
        
        Args:
            payload: Interactive component payload
            
        Returns:
            True if processed successfully
        """
        try:
            # Parse callback ID and action
            callback_id = payload.get("callback_id", "")
            actions = payload.get("actions", [])
            user = payload.get("user", {})
            
            self._logger.info(
                f"Slack interactive: callback_id={callback_id}, "
                f"user={user.get('id')}, actions={len(actions)}"
            )
            
            # Process actions
            for action in actions:
                action_type = action.get("type", "")
                action_value = action.get("value", "")
                
                self._logger.info(f"Action: {action_type} = {action_value}")
            
            return True
            
        except Exception as e:
            self._logger.error(f"Failed to process Slack interactive: {e}")
            return False


class SlackInteractiveHandler:
    """
    Handler for Slack interactive components.
    
    Processes button clicks, select menus, and modal submissions.
    """
    
    def __init__(self):
        """Initialize interactive handler."""
        self._logger = logging.getLogger(__name__)
    
    async def handle_view_submission(
        self,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Handle modal view submission.
        
        Args:
            payload: View submission payload
            
        Returns:
            Response to send back to Slack
        """
        view = payload.get("view", {})
        state_values = view.get("state", {}).get("values", {})
        
        # Extract form values
        values = {}
        for block_id, block_values in state_values.items():
            for action_id, action_data in block_values.items():
                values[action_id] = action_data.get("value", "")
        
        self._logger.info(f"View submission: {values}")
        
        return {"response_action": "clear"}
    
    async def handle_block_action(
        self,
        payload: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        Handle block kit action (button click, etc.).
        
        Args:
            payload: Block action payload
            
        Returns:
            Response to send back to Slack (acknowledge or update)
        """
        actions = payload.get("actions", [])
        
        if not actions:
            return None
        
        action = actions[0]
        action_type = action.get("type", "")
        
        self._logger.info(f"Block action: {action_type}")
        
        # Return None to acknowledge without response
        # Or return a response to update the message
        return None
    
    async def handle_shortcut(
        self,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Handle message shortcut.
        
        Args:
            payload: Shortcut payload
            
        Returns:
            Response to open modal
        """
        callback_id = payload.get("callback_id", "")
        
        return {
            "response_action": "open_modal",
            "view": {
                "type": "modal",
                "title": {"type": "plain_text", "text": "Shortcuts"},
                "blocks": [],
            }
        }