from typing import Any, Dict, List, Optional
from .base import Connector, AuthenticationError, ConnectorError
import aiohttp
import logging

logger = logging.getLogger(__name__)


class GoogleConnector(Connector):
    AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    API_URL = "https://www.googleapis.com"

    SCOPES = [
        "https://www.googleapis.com/auth/drive.readonly",
        "https://www.googleapis.com/auth/gmail.readonly",
    ]

    async def authenticate(self, code: Optional[str] = None, redirect_uri: Optional[str] = None) -> Dict[str, Any]:
        if not code:
            return self._get_authorization_url(redirect_uri)

        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(self.TOKEN_URL, data=data) as response:
                if response.status != 200:
                    text = await response.text()
                    raise AuthenticationError(f"Token exchange failed: {text}")
                token_data = await response.json()
                self._store_tokens(token_data)
                return token_data

    def _get_authorization_url(self, redirect_uri: str) -> Dict[str, Any]:
        import urllib.parse
        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": " ".join(self.SCOPES),
            "access_type": "offline",
            "prompt": "consent",
        }
        auth_url = f"{self.AUTH_URL}?{urllib.parse.urlencode(params)}"
        return {"authorization_url": auth_url}

    def _store_tokens(self, token_data: Dict[str, Any]) -> None:
        from datetime import datetime, timedelta
        self.access_token = token_data["access_token"]
        self.refresh_token = token_data.get("refresh_token")
        expires_in = token_data.get("expires_in", 3600)
        self.token_expires_at = datetime.utcnow() + timedelta(seconds=expires_in)

    async def _refresh_access_token(self) -> None:
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": self.refresh_token,
            "grant_type": "refresh_token",
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(self.TOKEN_URL, data=data) as response:
                if response.status != 200:
                    raise AuthenticationError("Failed to refresh token")
                token_data = await response.json()
                self._store_tokens(token_data)

    async def list_resources(self, resource_type: str, **kwargs) -> List[Dict[str, Any]]:
        await self._ensure_valid_token()
        headers = {"Authorization": f"Bearer {self.access_token}"}

        endpoints = {
            "drive": "/drive/v3/files",
            "gmail": "/gmail/v1/messages",
        }

        endpoint = endpoints.get(resource_type)
        if not endpoint:
            raise ConnectorError(f"Unknown resource type: {resource_type}")

        url = f"{self.API_URL}{endpoint}"
        params = kwargs.get("params", {})
        result = await self._request_with_retry("GET", url, headers=headers, params=params)
        return result.get("files", []) if resource_type == "drive" else result.get("messages", [])

    async def get_resource(self, resource_type: str, resource_id: str) -> Dict[str, Any]:
        await self._ensure_valid_token()
        headers = {"Authorization": f"Bearer {self.access_token}"}

        endpoints = {
            "drive": f"/drive/v3/files/{resource_id}",
            "gmail": f"/gmail/v1/messages/{resource_id}",
        }

        endpoint = endpoints.get(resource_type)
        if not endpoint:
            raise ConnectorError(f"Unknown resource type: {resource_type}")

        url = f"{self.API_URL}{endpoint}"
        return await self._request_with_retry("GET", url, headers=headers)

    async def watch(self, changes: Dict[str, Any]) -> None:
        logger.info(f"Google Pub/Sub webhook received: {changes}")
        message_data = changes.get("message", {})
        data = message_data.get("data", {})
        logger.info(f"Google watch notification: {data}")
        return None