"""
Microsoft Outlook connector.

Provides access to Outlook email, calendar, and contacts via Microsoft Graph API.
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from connectors.base import (
    BaseConnector,
    ConnectorCapability,
    ConnectorResult,
)


logger = logging.getLogger(__name__)


class OutlookConnector(BaseConnector):
    """
    Microsoft Outlook connector.
    
    Provides access to email messages, calendar events, and contacts
    using Microsoft Graph API with support for folders, search, and webhooks.
    """
    
    API_BASE_URL = "https://graph.microsoft.com/v1.0"
    
    def __init__(
        self,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ):
        """
        Initialize Outlook connector.
        
        Args:
            tenant_id: Tenant identifier
            credentials: OAuth tokens (access_token, refresh_token)
            config: Optional configuration
        """
        super().__init__(tenant_id, credentials, config)
        
        self.access_token = credentials.get("access_token", "")
        self.refresh_token = credentials.get("refresh_token", "")
        self.user_id = config.get("user_id", "me") if config else "me"
        
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def capabilities(self) -> List[ConnectorCapability]:
        return [
            ConnectorCapability.READ,
            ConnectorCapability.WRITE,
        ]
    
    async def connect(self) -> ConnectorResult:
        """Establish connection to Outlook."""
        try:
            self._client = httpx.AsyncClient(
                base_url=self.API_BASE_URL,
                headers={
                    "Authorization": f"Bearer {self.access_token}",
                    "Content-Type": "application/json",
                },
                timeout=self.config.get("timeout_seconds", 30),
            )
            
            # Verify connection
            response = await self._client.get(f"/me")
            
            if response.status_code == 200:
                self._connected = True
                self._logger.info(f"Connected to Outlook for tenant {self.tenant_id}")
                return ConnectorResult.success_result()
            elif response.status_code == 401:
                refresh_result = await self.refresh_token()
                if refresh_result.success:
                    return await self.connect()
                return ConnectorResult.error_result("Authentication failed")
            else:
                return ConnectorResult.error_result(
                    f"Connection failed: {response.status_code}"
                )
                
        except Exception as e:
            self._logger.error(f"Outlook connection error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def disconnect(self) -> ConnectorResult:
        """Close connection to Outlook."""
        if self._client:
            await self._client.aclose()
            self._client = None
        
        self._connected = False
        return ConnectorResult.success_result()
    
    async def read(
        self,
        resource: str,
        path: str = None,
        folder_id: str = None,
        message_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Read email messages or calendar events.
        
        Args:
            resource: 'message', 'calendar', 'event', 'contact', 'folder'
            path: Optional path (e.g., 'Inbox')
            folder_id: Folder ID (alternative to path)
            message_id: Message or event ID
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with resource data
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "message" or resource == "email":
                return await self._read_message(message_id, folder_id, kwargs)
            elif resource == "calendar" or resource == "event":
                return await self._read_event(message_id, kwargs)
            elif resource == "contact":
                return await self._read_contact(message_id, kwargs)
            elif resource == "folder":
                return await self._read_folder(folder_id, kwargs)
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
                
        except Exception as e:
            self._logger.error(f"Outlook read error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _read_message(
        self,
        message_id: Optional[str],
        folder_id: Optional[str],
        kwargs: Dict
    ) -> ConnectorResult:
        """Read a message or list messages in a folder."""
        if message_id:
            # Get specific message
            url = f"/me/messages/{message_id}"
            params = {}
            if kwargs.get("properties"):
                params["$select"] = ",".join(kwargs["properties"])
            
            response = await self._client.get(url, params=params)
        elif folder_id:
            # List messages in folder
            url = f"/me/mailFolders/{folder_id}/messages"
            params = self._build_list_params(kwargs)
            response = await self._client.get(url, params=params)
        elif kwargs.get("folder"):
            # List messages in named folder (e.g., 'Inbox')
            folder_name = kwargs["folder"]
            url = f"/me/mailFolders/{folder_name}/messages"
            params = self._build_list_params(kwargs)
            response = await self._client.get(url, params=params)
        else:
            # List messages from inbox
            url = "/me/messages"
            params = self._build_list_params(kwargs)
            response = await self._client.get(url, params=params)
        
        return self._process_response(response)
    
    async def _read_event(
        self,
        event_id: Optional[str],
        kwargs: Dict
    ) -> ConnectorResult:
        """Read calendar event or list events."""
        if event_id:
            url = f"/me/events/{event_id}"
            params = {}
            if kwargs.get("properties"):
                params["$select"] = ",".join(kwargs["properties"])
            
            response = await self._client.get(url, params=params)
        else:
            # List events - can filter by time range
            url = "/me/events"
            params = self._build_list_params(kwargs)
            
            # Add time range filter if provided
            if kwargs.get("start_date") and kwargs.get("end_date"):
                params["$filter"] = f"start/dateTime ge '{kwargs['start_date']}' and end/dateTime le '{kwargs['end_date']}'"
            
            response = await self._client.get(url, params=params)
        
        return self._process_response(response)
    
    async def _read_contact(
        self,
        contact_id: Optional[str],
        kwargs: Dict
    ) -> ConnectorResult:
        """Read contact or list contacts."""
        if contact_id:
            url = f"/me/contacts/{contact_id}"
            params = {}
            if kwargs.get("properties"):
                params["$select"] = ",".join(kwargs["properties"])
            
            response = await self._client.get(url, params=params)
        else:
            url = "/me/contacts"
            params = self._build_list_params(kwargs)
            response = await self._client.get(url, params=params)
        
        return self._process_response(response)
    
    async def _read_folder(
        self,
        folder_id: Optional[str],
        kwargs: Dict
    ) -> ConnectorResult:
        """Read mail folder info or list folders."""
        if folder_id:
            url = f"/me/mailFolders/{folder_id}"
            response = await self._client.get(url)
        else:
            # List all folders
            url = "/me/mailFolders"
            response = await self._client.get(url)
        
        return self._process_response(response)
    
    async def write(
        self,
        resource: str,
        data: Dict[str, Any],
        folder_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Create email message or calendar event.
        
        Args:
            resource: 'message', 'event', 'contact'
            data: Resource data to create
            folder_id: Target folder for messages
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with created resource
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "message" or resource == "email":
                return await self._create_message(data, folder_id)
            elif resource == "event" or resource == "calendar":
                return await self._create_event(data)
            elif resource == "contact":
                return await self._create_contact(data)
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
                
        except Exception as e:
            self._logger.error(f"Outlook write error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _create_message(
        self,
        data: Dict[str, Any],
        folder_id: Optional[str]
    ) -> ConnectorResult:
        """Create and send an email message."""
        if folder_id:
            url = f"/me/mailFolders/{folder_id}/messages"
        else:
            url = "/me/messages"
        
        response = await self._client.post(url, json=data)
        
        if response.status_code == 201:
            # If 'send' flag is set, send the message
            if data.get("send"):
                message = response.json()
                send_response = await self._client.post(
                    f"/me/messages/{message['id']}/send"
                )
                if send_response.status_code == 202:
                    return ConnectorResult.success_result(
                        data={"id": message["id"], "sent": True}
                    )
            
            return ConnectorResult.success_result(data=response.json())
        
        return self._handle_error_response(response)
    
    async def _create_event(
        self,
        data: Dict[str, Any]
    ) -> ConnectorResult:
        """Create a calendar event."""
        url = "/me/events"
        response = await self._client.post(url, json=data)
        
        if response.status_code == 201:
            return ConnectorResult.success_result(data=response.json())
        
        return self._handle_error_response(response)
    
    async def _create_contact(
        self,
        data: Dict[str, Any]
    ) -> ConnectorResult:
        """Create a contact."""
        url = "/me/contacts"
        response = await self._client.post(url, json=data)
        
        if response.status_code == 201:
            return ConnectorResult.success_result(data=response.json())
        
        return self._handle_error_response(response)
    
    async def modify(
        self,
        resource: str,
        resource_id: str,
        data: Dict[str, Any],
        **kwargs
    ) -> ConnectorResult:
        """
        Update existing email, event, or contact.
        
        Args:
            resource: Resource type
            resource_id: Resource identifier
            data: Update data
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with updated resource
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "message":
                url = f"/me/messages/{resource_id}"
            elif resource == "event":
                url = f"/me/events/{resource_id}"
            elif resource == "contact":
                url = f"/me/contacts/{resource_id}"
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
            
            response = await self._client.patch(url, json=data)
            
            if response.status_code == 200:
                return ConnectorResult.success_result(data=response.json())
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Outlook modify error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def delete(
        self,
        resource: str,
        resource_id: str,
        **kwargs
    ) -> ConnectorResult:
        """
        Delete email, event, or contact.
        
        Args:
            resource: Resource type
            resource_id: Resource identifier
            **kwargs: Additional options
            
        Returns:
            ConnectorResult indicating success or failure
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "message":
                url = f"/me/messages/{resource_id}"
            elif resource == "event":
                url = f"/me/events/{resource_id}"
            elif resource == "contact":
                url = f"/me/contacts/{resource_id}"
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
            
            response = await self._client.delete(url)
            
            if response.status_code == 204:
                return ConnectorResult.success_result()
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Outlook delete error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def refresh_token(self) -> ConnectorResult:
        """Refresh access token."""
        try:
            from core.auth.microsoft import MicrosoftOAuthHandler
            from app.config import get_settings
            
            settings = get_settings()
            handler = MicrosoftOAuthHandler(
                client_id=settings.microsoft.microsoft_client_id,
                client_secret=settings.microsoft.microsoft_client_secret,
                tenant_id=settings.microsoft.microsoft_tenant_id,
                redirect_uri=settings.microsoft.microsoft_redirect_uri,
            )
            
            result = await handler.refresh_token_handler(self.refresh_token)
            
            if result.success and result.token:
                self.access_token = result.token.access_token
                if result.token.refresh_token:
                    self.refresh_token = result.token.refresh_token
                return ConnectorResult.success_result(
                    data=result.token.to_dict()
                )
            else:
                return ConnectorResult.error_result(result.error or "Token refresh failed")
                
        except Exception as e:
            self._logger.error(f"Outlook token refresh error: {e}")
            return ConnectorResult.error_result(str(e))
    
    def _build_list_params(self, kwargs: Dict) -> Dict:
        """Build query parameters for list operations."""
        params = {
            "$top": kwargs.get("limit", 50),
        }
        
        if kwargs.get("skip"):
            params["$skip"] = kwargs["skip"]
        if kwargs.get("order_by"):
            params["$orderby"] = kwargs["order_by"]
        if kwargs.get("filter"):
            params["$filter"] = kwargs["filter"]
        
        if kwargs.get("properties"):
            params["$select"] = ",".join(kwargs["properties"])
        
        return params
    
    def _process_response(self, response: httpx.Response) -> ConnectorResult:
        """Process HTTP response and extract rate limit info."""
        self._parse_rate_limit_headers(dict(response.headers))
        
        if response.status_code == 200:
            data = response.json()
            # Handle both single items and collections
            if "value" in data:
                return ConnectorResult.success_result(
                    data=data["value"],
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            return ConnectorResult.success_result(
                data=data,
                rate_limit_remaining=self._rate_limit_remaining,
            )
        elif response.status_code == 401:
            return ConnectorResult.error_result("Authentication expired")
        elif response.status_code == 429:
            retry_after = int(response.headers.get("Retry-After", 60))
            return ConnectorResult.error_result(
                "Rate limit exceeded",
                retry_after=retry_after,
            )
        else:
            return ConnectorResult.error_result(
                f"Request failed: {response.status_code}"
            )
    
    def _handle_error_response(self, response: httpx.Response) -> ConnectorResult:
        """Handle error response."""
        self._parse_rate_limit_headers(dict(response.headers))
        
        if response.status_code == 429:
            retry_after = int(response.headers.get("Retry-After", 60))
            return ConnectorResult.error_result(
                "Rate limit exceeded",
                retry_after=retry_after,
            )
        
        try:
            error_data = response.json()
            error_message = error_data.get("error", {}).get("message", "Unknown error")
        except Exception:
            error_message = f"Request failed: {response.status_code}"
        
        return ConnectorResult.error_result(error_message)