from typing import Any, Dict, List, Optional
from .base import Connector, AuthenticationError, ConnectorError
import aiohttp
import logging

logger = logging.getLogger(__name__)


class SlackConnector(Connector):
    API_URL = "https://slack.com/api"
    SCOPES = ["channels:read", "chat:write", "files:read"]

    async def authenticate(self, code: Optional[str] = None, redirect_uri: Optional[str] = None) -> Dict[str, Any]:
        if not code:
            return self._get_authorization_url(redirect_uri)

        token_url = "https://slack.com/api/oauth.v2.access"
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(token_url, data=data) as response:
                if response.status != 200:
                    raise AuthenticationError("Token exchange failed")
                token_data = await response.json()
                if not token_data.get("ok"):
                    raise AuthenticationError(f"Slack auth failed: {token_data.get('error')}")
                self._store_tokens(token_data)
                return token_data

    def _get_authorization_url(self, redirect_uri: str) -> Dict[str, Any]:
        import urllib.parse
        params = {
            "client_id": self.client_id,
            "scope": " ".join(self.SCOPES),
            "redirect_uri": redirect_uri,
        }
        auth_url = f"https://slack.com/oauth/v2/authorize?{urllib.parse.urlencode(params)}"
        return {"authorization_url": auth_url}

    def _store_tokens(self, token_data: Dict[str, Any]) -> None:
        from datetime import datetime, timedelta
        authed_user = token_data.get("authed_user", {})
        self.access_token = token_data.get("access_token") or authed_user.get("access_token")
        self.refresh_token = token_data.get("refresh_token")
        expires_in = token_data.get("expires_in", 3600)
        self.token_expires_at = datetime.utcnow() + timedelta(seconds=expires_in)

    async def _refresh_access_token(self) -> None:
        refresh_url = "https://slack.com/api/oauth.v2.access"
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": self.refresh_token,
            "grant_type": "refresh_token",
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(refresh_url, data=data) as response:
                if response.status != 200:
                    raise AuthenticationError("Failed to refresh token")
                token_data = await response.json()
                if not token_data.get("ok"):
                    raise AuthenticationError(f"Refresh failed: {token_data.get('error')}")
                self._store_tokens(token_data)

    async def list_resources(self, resource_type: str, **kwargs) -> List[Dict[str, Any]]:
        await self._ensure_valid_token()
        headers = {"Authorization": f"Bearer {self.access_token}"}

        endpoints = {
            "channels": "/conversations.list",
            "files": "/files.list",
        }

        endpoint = endpoints.get(resource_type)
        if not endpoint:
            raise ConnectorError(f"Unknown resource type: {resource_type}")

        url = f"{self.API_URL}{endpoint}"
        params = kwargs.get("params", {})
        result = await self._request_with_retry("GET", url, headers=headers, params=params)
        if not result.get("ok"):
            raise ConnectorError(f"Slack API error: {result.get('error')}")
        return result.get(resource_type, [])

    async def get_resource(self, resource_type: str, resource_id: str) -> Dict[str, Any]:
        await self._ensure_valid_token()
        headers = {"Authorization": f"Bearer {self.access_token}"}

        endpoints = {
            "channel": f"/conversations.info?channel={resource_id}",
            "file": f"/files.info?file={resource_id}",
        }

        endpoint = endpoints.get(resource_type)
        if not endpoint:
            raise ConnectorError(f"Unknown resource type: {resource_type}")

        url = f"{self.API_URL}{endpoint}"
        result = await self._request_with_retry("GET", url, headers=headers)
        if not result.get("ok"):
            raise ConnectorError(f"Slack API error: {result.get('error')}")
        return result

    async def post_message(self, channel: str, text: str) -> Dict[str, Any]:
        await self._ensure_valid_token()
        headers = {"Authorization": f"Bearer {self.access_token}"}
        url = f"{self.API_URL}/chat.postMessage"
        payload = {"channel": channel, "text": text}
        result = await self._request_with_retry("POST", url, headers=headers, json=payload)
        if not result.get("ok"):
            raise ConnectorError(f"Slack API error: {result.get('error')}")
        return result

    async def watch(self, changes: Dict[str, Any]) -> None:
        logger.info(f"Slack webhook received: {changes}")
        challenge = changes.get("challenge")
        if challenge:
            return {"challenge": challenge}
        event = changes.get("event", {})
        event_type = event.get("type")
        logger.info(f"Slack event type: {event_type}")
        return None