from typing import Any, Dict, List, Optional
from .base import Connector, AuthenticationError, ConnectorError
import aiohttp
import logging

logger = logging.getLogger(__name__)


class MicrosoftConnector(Connector):
    AUTHORITY_URL = "https://login.microsoftonline.com"
    GRAPH_URL = "https://graph.microsoft.com/v1.0"

    SCOPES = [
        "Files.Read.All",
        "Mail.Read",
        "Sites.Read.All",
        "User.Read",
    ]

    def __init__(self, client_id: str, client_secret: str, tenant_id: str):
        super().__init__(client_id, client_secret, tenant_id)
        self.tenant_id = tenant_id

    async def authenticate(self, code: Optional[str] = None, redirect_uri: Optional[str] = None) -> Dict[str, Any]:
        if not code:
            return self._get_authorization_url(redirect_uri)

        token_url = f"{self.AUTHORITY_URL}/{self.tenant_id}/oauth2/v2.0/token"
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
            "scope": " ".join(self.SCOPES),
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(token_url, data=data) as response:
                if response.status != 200:
                    text = await response.text()
                    raise AuthenticationError(f"Token exchange failed: {text}")
                token_data = await response.json()
                self._store_tokens(token_data)
                return token_data

    def _get_authorization_url(self, redirect_uri: str) -> Dict[str, Any]:
        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": " ".join(self.SCOPES),
            "response_mode": "query",
        }
        import urllib.parse
        auth_url = f"{self.AUTHORITY_URL}/common/oauth2/v2.0/authorize?{urllib.parse.urlencode(params)}"
        return {"authorization_url": auth_url}

    def _store_tokens(self, token_data: Dict[str, Any]) -> None:
        from datetime import datetime, timedelta
        self.access_token = token_data["access_token"]
        self.refresh_token = token_data.get("refresh_token")
        expires_in = token_data.get("expires_in", 3600)
        self.token_expires_at = datetime.utcnow() + timedelta(seconds=expires_in)

    async def _refresh_access_token(self) -> None:
        token_url = f"{self.AUTHORITY_URL}/{self.tenant_id}/oauth2/v2.0/token"
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": self.refresh_token,
            "grant_type": "refresh_token",
            "scope": " ".join(self.SCOPES),
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(token_url, data=data) as response:
                if response.status != 200:
                    raise AuthenticationError("Failed to refresh token")
                token_data = await response.json()
                self._store_tokens(token_data)

    async def list_resources(self, resource_type: str, **kwargs) -> List[Dict[str, Any]]:
        await self._ensure_valid_token()
        headers = {"Authorization": f"Bearer {self.access_token}"}

        endpoints = {
            "onedrive": "/me/drive/root/children",
            "mail": "/me/mailFolders/inbox/messages",
            "sharepoint": "/sites/root/lists",
        }

        endpoint = endpoints.get(resource_type)
        if not endpoint:
            raise ConnectorError(f"Unknown resource type: {resource_type}")

        url = f"{self.GRAPH_URL}{endpoint}"
        result = await self._request_with_retry("GET", url, headers=headers)
        return result.get("value", [])

    async def get_resource(self, resource_type: str, resource_id: str) -> Dict[str, Any]:
        await self._ensure_valid_token()
        headers = {"Authorization": f"Bearer {self.access_token}"}

        endpoints = {
            "onedrive": f"/me/drive/items/{resource_id}",
            "mail": f"/me/mailFolders/inbox/messages/{resource_id}",
            "sharepoint": f"/sites/root/lists/{resource_id}",
        }

        endpoint = endpoints.get(resource_type)
        if not endpoint:
            raise ConnectorError(f"Unknown resource type: {resource_type}")

        url = f"{self.GRAPH_URL}{endpoint}"
        return await self._request_with_retry("GET", url, headers=headers)

    async def watch(self, changes: Dict[str, Any]) -> None:
        logger.info(f"Microsoft webhook received: {changes}")
        subscription_id = changes.get("subscriptionId")
        subscription_expiry = changes.get("subscriptionExpirationDateTime")
        client_state = changes.get("clientState")
        logger.info(f"Subscription {subscription_id} expires at {subscription_expiry}")
        return None