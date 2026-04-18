"""
Gmail connector.

Provides access to Gmail messages and labels via Google Gmail API.
"""

import logging
from typing import Any, Dict, List, Optional

import httpx

from connectors.base import (
    BaseConnector,
    ConnectorCapability,
    ConnectorResult,
)


logger = logging.getLogger(__name__)


class GmailConnector(BaseConnector):
    """
    Gmail connector.
    
    Provides read and write operations for Gmail messages
    using the Gmail API.
    """
    
    API_BASE_URL = "https://gmail.googleapis.com/gmail/v1"
    
    def __init__(
        self,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ):
        """
        Initialize Gmail connector.
        
        Args:
            tenant_id: Tenant identifier
            credentials: OAuth tokens
            config: Optional configuration
        """
        super().__init__(tenant_id, credentials, config)
        
        self.access_token = credentials.get("access_token", "")
        self.refresh_token = credentials.get("refresh_token", "")
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def capabilities(self) -> List[ConnectorCapability]:
        return [
            ConnectorCapability.READ,
            ConnectorCapability.WRITE,
        ]
    
    async def connect(self) -> ConnectorResult:
        """Establish connection to Gmail."""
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
            response = await self._client.get("/profile", params={"userId": "me"})
            
            if response.status_code == 200:
                self._connected = True
                self._logger.info(f"Connected to Gmail for tenant {self.tenant_id}")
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
            self._logger.error(f"Gmail connection error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def disconnect(self) -> ConnectorResult:
        """Close connection to Gmail."""
        if self._client:
            await self._client.aclose()
            self._client = None
        
        self._connected = False
        return ConnectorResult.success_result()
    
    async def read(
        self,
        resource: str,
        message_id: str = None,
        label_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Read messages or list messages in a label.
        
        Args:
            resource: 'message' or 'messages'
            message_id: Message ID for single message
            label_id: Label ID for listing
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with message data or list
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "message" and message_id:
                return await self._get_message(message_id, kwargs)
            elif resource == "messages" or label_id:
                return await self._list_messages(label_id, kwargs)
            else:
                return ConnectorResult.error_result("Must provide message_id or label_id")
                
        except Exception as e:
            self._logger.error(f"Gmail read error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _get_message(self, message_id: str, kwargs: Dict) -> ConnectorResult:
        """Get a single message by ID."""
        url = f"/users/me/messages/{message_id}"
        
        params = {}
        if kwargs.get("format"):
            params["format"] = kwargs["format"]  # 'full', 'metadata', 'raw'
        if kwargs.get("metadata_headers"):
            params["metadataHeaders"] = kwargs["metadata_headers"]
        
        response = await self._client.get(url, params=params)
        
        if response.status_code == 200:
            return ConnectorResult.success_result(
                data=response.json(),
                rate_limit_remaining=self._rate_limit_remaining,
            )
        
        return self._handle_error_response(response)
    
    async def _list_messages(self, label_id: Optional[str], kwargs: Dict) -> ConnectorResult:
        """List messages, optionally filtered by label."""
        url = "/users/me/messages"
        
        params = {"maxResults": kwargs.get("limit", 50)}
        
        if label_id:
            params["labelIds"] = label_id
        elif kwargs.get("query"):
            params["q"] = kwargs["query"]
        
        if kwargs.get("page_token"):
            params["pageToken"] = kwargs["page_token"]
        
        response = await self._client.get(url, params=params)
        
        if response.status_code == 200:
            data = response.json()
            return ConnectorResult.success_result(
                data={
                    "messages": data.get("messages", []),
                    "nextPageToken": data.get("nextPageToken"),
                    "resultSizeEstimate": data.get("resultSizeEstimate"),
                },
                rate_limit_remaining=self._rate_limit_remaining,
            )
        
        return self._handle_error_response(response)
    
    async def write(
        self,
        resource: str,
        data: Dict[str, Any],
        **kwargs
    ) -> ConnectorResult:
        """
        Send email message.
        
        Args:
            resource: 'message'
            data: Message data (to, subject, body, etc.)
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with sent message info
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource != "message":
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
            
            # Build email content
            import base64
            
            message = self._build_email_message(data)
            encoded_message = base64.urlsafe_b64encode(message).decode()
            
            payload = {"raw": encoded_message}
            
            response = await self._client.post(
                "/users/me/messages/send",
                json=payload,
            )
            
            if response.status_code == 200:
                return ConnectorResult.success_result(
                    data=response.json(),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Gmail write error: {e}")
            return ConnectorResult.error_result(str(e))
    
    def _build_email_message(self, data: Dict[str, Any]) -> bytes:
        """Build RFC 2822 email message."""
        import email.mime.multipart
        import email.mime.text
        
        msg = email.mime.multipart.MIMEMultipart()
        
        if data.get("to"):
            msg["To"] = data["to"]
        if data.get("cc"):
            msg["Cc"] = data["cc"]
        if data.get("bcc"):
            msg["Bcc"] = data["bcc"]
        if data.get("from"):
            msg["From"] = data["from"]
        if data.get("subject"):
            msg["Subject"] = data["subject"]
        
        # Body
        if data.get("body"):
            body_type = data.get("body_type", "plain")
            body = email.mime.text.MIMEText(data["body"], body_type)
            msg.attach(body)
        
        # Attachments
        if data.get("attachments"):
            for attachment in data["attachments"]:
                # attachment should be (filename, content, mime_type)
                part = email.mime.text.MIMEText(attachment["content"], attachment.get("type", "application/octet-stream"))
                part.add_header(
                    "Content-Disposition",
                    "attachment",
                    filename=attachment["name"]
                )
                msg.attach(part)
        
        return msg.as_bytes()
    
    async def modify(
        self,
        resource: str,
        resource_id: str,
        data: Dict[str, Any],
        **kwargs
    ) -> ConnectorResult:
        """
        Modify message (add/remove labels).
        
        Args:
            resource: Resource type ('message')
            resource_id: Message ID
            data: Modification data (addLabels, removeLabels)
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with updated message
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource != "message":
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
            
            url = f"/users/me/messages/{resource_id}/modify"
            
            payload = {}
            if data.get("add_labels"):
                payload["addLabelIds"] = data["add_labels"]
            if data.get("remove_labels"):
                payload["removeLabelIds"] = data["remove_labels"]
            
            if not payload:
                return ConnectorResult.error_result("No modification specified")
            
            response = await self._client.post(url, json=payload)
            
            if response.status_code == 200:
                return ConnectorResult.success_result(
                    data=response.json(),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Gmail modify error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def delete(
        self,
        resource: str,
        resource_id: str,
        **kwargs
    ) -> ConnectorResult:
        """
        Trash or permanently delete message.
        
        Args:
            resource: Resource type ('message')
            resource_id: Message ID
            **kwargs: Additional options
            
        Returns:
            ConnectorResult indicating success or failure
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource != "message":
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
            
            # Trash by default, permanent delete with force
            if kwargs.get("force"):
                url = f"/users/me/messages/{resource_id}"
                response = await self._client.delete(url)
            else:
                # Trash message
                url = f"/users/me/messages/{resource_id}/trash"
                response = await self._client.post(url, json={})
            
            if response.status_code == 200 or response.status_code == 204:
                return ConnectorResult.success_result()
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Gmail delete error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def refresh_token(self) -> ConnectorResult:
        """Refresh access token."""
        try:
            from core.auth.google import GoogleOAuthHandler
            from app.config import get_settings
            
            settings = get_settings()
            handler = GoogleOAuthHandler(
                client_id=settings.google.google_client_id,
                client_secret=settings.google.google_client_secret,
                redirect_uri=settings.google.google_redirect_uri,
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
            self._logger.error(f"Gmail token refresh error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def list_labels(self, **kwargs) -> ConnectorResult:
        """
        List available labels.
        
        Args:
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with labels list
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        try:
            response = await self._client.get(
                "/users/me/labels",
                params={"fields": "labels(id,name,type,messagesTotal)"}
            )
            
            if response.status_code == 200:
                data = response.json()
                return ConnectorResult.success_result(
                    data=data.get("labels", []),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Gmail list labels error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def search(
        self,
        query: str,
        **kwargs
    ) -> ConnectorResult:
        """
        Search messages using Gmail search syntax.
        
        Args:
            query: Search query (Gmail search syntax)
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with matching messages
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        kwargs["query"] = query
        return await self._list_messages(None, kwargs)
    
    def _handle_error_response(self, response: httpx.Response) -> ConnectorResult:
        """Handle error response."""
        if "X-RateLimit-Remaining" in response.headers:
            try:
                self._rate_limit_remaining = int(response.headers["X-RateLimit-Remaining"])
            except (ValueError, TypeError):
                pass
        
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            return ConnectorResult.error_result(
                "Rate limit exceeded",
                retry_after=int(retry_after) if retry_after else 60,
            )
        
        try:
            error_data = response.json()
            error_message = error_data.get("error", {}).get("message", "Unknown error")
        except Exception:
            error_message = f"Request failed: {response.status_code}"
        
        return ConnectorResult.error_result(error_message)