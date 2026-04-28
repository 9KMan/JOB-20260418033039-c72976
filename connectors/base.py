from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
import asyncio
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class ConnectorError(Exception):
    pass


class RateLimitError(ConnectorError):
    pass


class AuthenticationError(ConnectorError):
    pass


class Connector(ABC):
    def __init__(self, client_id: str, client_secret: str, tenant_id: Optional[str] = None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.tenant_id = tenant_id
        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.token_expires_at: Optional[datetime] = None

    @abstractmethod
    async def authenticate(self, code: Optional[str] = None, redirect_uri: Optional[str] = None) -> Dict[str, Any]:
        pass

    @abstractmethod
    async def list_resources(self, resource_type: str, **kwargs) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    async def get_resource(self, resource_type: str, resource_id: str) -> Dict[str, Any]:
        pass

    @abstractmethod
    async def watch(self, changes: Dict[str, Any]) -> None:
        pass

    async def _ensure_valid_token(self) -> str:
        if not self.access_token or self._is_token_expired():
            if self.refresh_token:
                await self._refresh_access_token()
            else:
                raise AuthenticationError("No valid token available")
        return self.access_token

    def _is_token_expired(self) -> bool:
        if not self.token_expires_at:
            return True
        return datetime.utcnow() >= self.token_expires_at - timedelta(minutes=5)

    async def _refresh_access_token(self) -> None:
        raise NotImplementedError("Subclass must implement _refresh_access_token")

    async def _handle_rate_limit(self, response_headers: Dict[str, str]) -> None:
        retry_after = int(response_headers.get("Retry-After", 60))
        logger.warning(f"Rate limited. Waiting {retry_after} seconds")
        await asyncio.sleep(retry_after)

    async def _request_with_retry(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        json: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        max_retries: int = 3,
    ) -> Dict[str, Any]:
        import aiohttp

        for attempt in range(max_retries):
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.request(
                        method, url, headers=headers, json=json, params=params
                    ) as response:
                        if response.status == 429:
                            await self._handle_rate_limit(dict(response.headers))
                            continue
                        if response.status == 401:
                            await self._refresh_access_token()
                            headers["Authorization"] = f"Bearer {self.access_token}"
                            continue
                        if response.status >= 400:
                            text = await response.text()
                            raise ConnectorError(f"Request failed: {response.status} - {text}")
                        return await response.json()
            except aiohttp.ClientError as e:
                if attempt == max_retries - 1:
                    raise ConnectorError(f"Request failed after {max_retries} attempts: {e}")
                await asyncio.sleep(2**attempt)
        return {}