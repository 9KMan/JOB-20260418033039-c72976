"""
Slack connector.

Provides access to Slack channels, messages, and files via Slack API.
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


class SlackConnector(BaseConnector):
    """
    Slack connector.
    
    Provides read, write, and webhook operations for Slack
    using the Slack API.
    """
    
    API_BASE_URL = "https://slack.com/api"
    
    def __init__(
        self,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ):
        """
        Initialize Slack connector.
        
        Args:
            tenant_id: Tenant identifier
            credentials: OAuth tokens (access_token)
            config: Optional configuration
        """
        super().__init__(tenant_id, credentials, config)
        
        self.access_token = credentials.get("access_token", "")
        self.team_id = credentials.get("team_id", "")
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def capabilities(self) -> List[ConnectorCapability]:
        return [
            ConnectorCapability.READ,
            ConnectorCapability.WRITE,
            ConnectorCapability.WEBHOOK,
        ]
    
    async def connect(self) -> ConnectorResult:
        """Establish connection to Slack."""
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
            response = await self._client.get("/auth.test")
            
            if response.status_code == 200:
                data = response.json()
                if data.get("ok"):
                    self.team_id = data.get("team_id", "")
                    self._connected = True
                    self._logger.info(f"Connected to Slack for tenant {self.tenant_id}")
                    return ConnectorResult.success_result(
                        data={"team": data.get("team"), "user": data.get("user")}
                    )
                else:
                    return ConnectorResult.error_result(
                        data.get("error", "Authentication failed")
                    )
            else:
                return ConnectorResult.error_result(
                    f"Connection failed: {response.status_code}"
                )
                
        except Exception as e:
            self._logger.error(f"Slack connection error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def disconnect(self) -> ConnectorResult:
        """Close connection to Slack."""
        if self._client:
            await self._client.aclose()
            self._client = None
        
        self._connected = False
        return ConnectorResult.success_result()
    
    async def read(
        self,
        resource: str,
        channel_id: str = None,
        message_ts: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Read channels, messages, or other resources.
        
        Args:
            resource: 'channel', 'channels', 'message', 'messages', 'file'
            channel_id: Channel ID
            message_ts: Message timestamp for single message
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with resource data
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "channels" or resource == "channel_list":
                return await self._list_channels(kwargs)
            elif resource == "channel" and channel_id:
                return await self._get_channel(channel_id)
            elif resource == "messages":
                return await self._list_messages(channel_id, kwargs)
            elif resource == "message" and channel_id and message_ts:
                return await self._get_message(channel_id, message_ts)
            elif resource == "files":
                return await self._list_files(kwargs)
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
                
        except Exception as e:
            self._logger.error(f"Slack read error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _list_channels(self, kwargs: Dict) -> ConnectorResult:
        """List all channels."""
        params = {}
        if kwargs.get("types"):
            params["types"] = kwargs["types"]  # 'public_channel,private_channel'
        if kwargs.get("exclude_archived"):
            params["exclude_archived"] = "true"
        
        response = await self._client.get("/conversations.list", params=params)
        
        if response.status_code == 200:
            data = response.json()
            if data.get("ok"):
                return ConnectorResult.success_result(
                    data=data.get("channels", []),
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
            else:
                return ConnectorResult.error_result(data.get("error", "API error"))
        
        return self._handle_error_response(response)
    
    async def _get_channel(self, channel_id: str) -> ConnectorResult:
        """Get channel information."""
        response = await self._client.get(
            "/conversations.info",
            params={"channel": channel_id}
        )
        
        if response.status_code == 200:
            data = response.json()
            if data.get("ok"):
                return ConnectorResult.success_result(
                    data=data.get("channel"),
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
        
        return self._handle_error_response(response)
    
    async def _list_messages(self, channel_id: Optional[str], kwargs: Dict) -> ConnectorResult:
        """List messages in a channel."""
        if not channel_id:
            return ConnectorResult.error_result("channel_id required")
        
        params = {
            "channel": channel_id,
            "limit": kwargs.get("limit", 50),
        }
        
        if kwargs.get("cursor"):
            params["cursor"] = kwargs["cursor"]
        if kwargs.get("oldest"):
            params["oldest"] = kwargs["oldest"]
        if kwargs.get("latest"):
            params["latest"] = kwargs["latest"]
        
        response = await self._client.get("/conversations.history", params=params)
        
        if response.status_code == 200:
            data = response.json()
            if data.get("ok"):
                return ConnectorResult.success_result(
                    data={
                        "messages": data.get("messages", []),
                        "has_more": data.get("has_more"),
                        "pin_count": data.get("pin_count"),
                    },
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
        
        return self._handle_error_response(response)
    
    async def _get_message(self, channel_id: str, message_ts: str) -> ConnectorResult:
        """Get a single message."""
        response = await self._client.get(
            "/conversations.history",
            params={
                "channel": channel_id,
                "latest": message_ts,
                "limit": 1,
                "inclusive": "true",
            }
        )
        
        if response.status_code == 200:
            data = response.json()
            if data.get("ok") and data.get("messages"):
                return ConnectorResult.success_result(
                    data=data["messages"][0],
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
        
        return self._handle_error_response(response)
    
    async def _list_files(self, kwargs: Dict) -> ConnectorResult:
        """List files."""
        params = {}
        
        if kwargs.get("channel"):
            params["channel"] = kwargs["channel"]
        if kwargs.get("user"):
            params["user"] = kwargs["user"]
        if kwargs.get("count"):
            params["count"] = kwargs["count"]
        
        response = await self._client.get("/files.list", params=params)
        
        if response.status_code == 200:
            data = response.json()
            if data.get("ok"):
                return ConnectorResult.success_result(
                    data=data.get("files", []),
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
        
        return self._handle_error_response(response)
    
    async def write(
        self,
        resource: str,
        data: Dict[str, Any],
        channel_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Send messages or create channels.
        
        Args:
            resource: 'message', 'channel'
            data: Message or channel data
            channel_id: Target channel ID
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with operation result
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "message":
                return await self._send_message(channel_id, data, kwargs)
            elif resource == "channel":
                return await self._create_channel(data)
            elif resource == "file":
                return await self._upload_file(channel_id, data, kwargs)
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
                
        except Exception as e:
            self._logger.error(f"Slack write error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _send_message(
        self,
        channel_id: Optional[str],
        data: Dict[str, Any],
        kwargs: Dict
    ) -> ConnectorResult:
        """Send a message to a channel."""
        if not channel_id:
            return ConnectorResult.error_result("channel_id required")
        
        payload = {
            "channel": channel_id,
            "text": data.get("text", ""),
        }
        
        if data.get("blocks"):
            payload["blocks"] = data["blocks"]
        if data.get("attachments"):
            payload["attachments"] = data["attachments"]
        if data.get("thread_ts"):
            payload["thread_ts"] = data["thread_ts"]
        if data.get("reply_broadcast"):
            payload["reply_broadcast"] = "true"
        
        response = await self._client.post("/chat.postMessage", json=payload)
        
        if response.status_code == 200:
            result_data = response.json()
            if result_data.get("ok"):
                return ConnectorResult.success_result(
                    data={
                        "ts": result_data.get("ts"),
                        "channel": result_data.get("channel"),
                    },
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
        
        return self._handle_error_response(response)
    
    async def _create_channel(self, data: Dict[str, Any]) -> ConnectorResult:
        """Create a new channel."""
        payload = {
            "name": data.get("name"),
        }
        
        if data.get("is_private"):
            response = await self._client.post("/conversations.create", json=payload)
        else:
            response = await self._client.post("/conversations.create", json=payload)
        
        if response.status_code == 200:
            result_data = response.json()
            if result_data.get("ok"):
                return ConnectorResult.success_result(
                    data=result_data.get("channel"),
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
        
        return self._handle_error_response(response)
    
    async def _upload_file(
        self,
        channel_id: Optional[str],
        data: Dict[str, Any],
        kwargs: Dict
    ) -> ConnectorResult:
        """Upload a file to Slack."""
        if not channel_id:
            return ConnectorResult.error_result("channel_id required")
        
        # Note: File upload typically uses multipart form data
        # This is a simplified implementation
        url = f"{self.API_BASE_URL}/files.upload"
        
        files = {"file": (data.get("filename"), data.get("content"), data.get("type", "auto"))}
        data_form = {
            "channel": channel_id,
            "title": data.get("title", ""),
            "initial_comment": data.get("comment", ""),
        }
        
        response = await self._client.post(url, data=data_form, files=files)
        
        if response.status_code == 200:
            result_data = response.json()
            if result_data.get("ok"):
                return ConnectorResult.success_result(
                    data=result_data.get("file"),
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
        
        return self._handle_error_response(response)
    
    async def modify(
        self,
        resource: str,
        resource_id: str,
        data: Dict[str, Any],
        **kwargs
    ) -> ConnectorResult:
        """
        Modify message or channel.
        
        Args:
            resource: Resource type
            resource_id: Resource identifier
            data: Modification data
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with updated resource
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "message":
                # Update message text
                payload = {
                    "channel": kwargs.get("channel"),
                    "ts": resource_id,
                    "text": data.get("text"),
                }
                
                if data.get("blocks"):
                    payload["blocks"] = data["blocks"]
                
                response = await self._client.post("/chat.update", json=payload)
                
                if response.status_code == 200:
                    result_data = response.json()
                    if result_data.get("ok"):
                        return ConnectorResult.success_result(
                            data=result_data.get("channel"),
                            rate_limit_remaining=self._parse_rate_limit(response.headers),
                        )
            elif resource == "channel":
                # Update channel topic or name
                payload = {}
                if data.get("name"):
                    payload["name"] = data["name"]
                if data.get("topic"):
                    payload["topic"] = data["topic"]
                
                if payload:
                    payload["channel"] = resource_id
                    response = await self._client.post("/conversations.setTopic", json=payload)
                    
                    if response.status_code == 200:
                        result_data = response.json()
                        if result_data.get("ok"):
                            return ConnectorResult.success_result(
                                data={"topic": result_data.get("topic")},
                                rate_limit_remaining=self._parse_rate_limit(response.headers),
                            )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Slack modify error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def delete(
        self,
        resource: str,
        resource_id: str,
        **kwargs
    ) -> ConnectorResult:
        """
        Delete message or file.
        
        Args:
            resource: Resource type
            resource_id: Resource identifier
            **kwargs: Additional options (channel for messages)
            
        Returns:
            ConnectorResult indicating success or failure
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "message":
                payload = {
                    "channel": kwargs.get("channel"),
                    "ts": resource_id,
                }
                
                response = await self._client.post("/chat.delete", json=payload)
            elif resource == "file":
                response = await self._client.post(
                    "/files.delete",
                    params={"file": resource_id}
                )
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
            
            if response.status_code == 200:
                result_data = response.json()
                if result_data.get("ok"):
                    return ConnectorResult.success_result()
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Slack delete error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def refresh_token(self) -> ConnectorResult:
        """Refresh access token (Slack doesn't have refresh tokens)."""
        # Slack tokens don't expire by default, but can be rotated
        try:
            response = await self._client.post("/auth.test")
            
            if response.status_code == 200:
                data = response.json()
                if data.get("ok"):
                    return ConnectorResult.success_result()
            
            return ConnectorResult.error_result("Token validation failed")
            
        except Exception as e:
            self._logger.error(f"Slack token refresh error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def get_channel_members(self, channel_id: str) -> ConnectorResult:
        """Get members of a channel."""
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        try:
            response = await self._client.get(
                "/conversations.members",
                params={"channel": channel_id}
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get("ok"):
                    return ConnectorResult.success_result(
                        data={
                            "members": data.get("members", []),
                            "has_more": data.get("has_more"),
                        },
                        rate_limit_remaining=self._parse_rate_limit(response.headers),
                    )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Slack get channel members error: {e}")
            return ConnectorResult.error_result(str(e))
    
    def _parse_rate_limit(self, headers: Dict) -> Optional[int]:
        """Parse rate limit from response headers."""
        # Slack uses these headers
        if "X-OAuth-Bsc-Limit" in headers:
            try:
                return int(headers["X-OAuth-Bsc-Limit"])
            except (ValueError, TypeError):
                pass
        return None
    
    def _handle_error_response(self, response: httpx.Response) -> ConnectorResult:
        """Handle error response."""
        try:
            data = response.json()
            if data.get("ok") is False:
                error_message = data.get("error", "Unknown error")
                return ConnectorResult.error_result(error_message)
        except Exception:
            pass
        
        return ConnectorResult.error_result(f"Request failed: {response.status_code}")