from typing import Any, Dict, List, Optional
from .base import Connector, ConnectorError
import aiohttp
import logging

logger = logging.getLogger(__name__)


class SAPConnector(Connector):
    def __init__(self, client_id: str, client_secret: str, base_url: str):
        super().__init__(client_id, client_secret)
        self.base_url = base_url.rstrip("/")

    async def authenticate(self, code: Optional[str] = None, redirect_uri: Optional[str] = None) -> Dict[str, Any]:
        token_url = f"{self.base_url}/oauth/token"
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "grant_type": "client_credentials",
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(token_url, data=data) as response:
                if response.status != 200:
                    text = await response.text()
                    raise ConnectorError(f"SAP auth failed: {text}")
                token_data = await response.json()
                self.access_token = token_data.get("access_token")
                self.token_expires_at = None
                return token_data

    async def list_resources(self, resource_type: str, **kwargs) -> List[Dict[str, Any]]:
        await self._ensure_valid_token()
        headers = {"Authorization": f"Bearer {self.access_token}"}

        endpoints = {
            "materials": "/sap/opu/odata/sap/MATERIAL_MASTER_SRV/Materials",
            "vendors": "/sap/opu/odata/sap/VENDOR_SRV/Vendors",
            "invoices": "/sap/opu/odata/sap/INVOICE_SRV/Invoices",
        }

        endpoint = endpoints.get(resource_type)
        if not endpoint:
            raise ConnectorError(f"Unknown resource type: {resource_type}")

        url = f"{self.base_url}{endpoint}"
        result = await self._request_with_retry("GET", url, headers=headers)
        return result.get("d", {}).get("results", [])

    async def get_resource(self, resource_type: str, resource_id: str) -> Dict[str, Any]:
        await self._ensure_valid_token()
        headers = {"Authorization": f"Bearer {self.access_token}"}

        endpoints = {
            "material": f"/sap/opu/odata/sap/MATERIAL_MASTER_SRV/Materials('{resource_id}')",
            "vendor": f"/sap/opu/odata/sap/VENDOR_SRV/Vendors('{resource_id}')",
            "invoice": f"/sap/opu/odata/sap/INVOICE_SRV/Invoices('{resource_id}')",
        }

        endpoint = endpoints.get(resource_type)
        if not endpoint:
            raise ConnectorError(f"Unknown resource type: {resource_type}")

        url = f"{self.base_url}{endpoint}"
        result = await self._request_with_retry("GET", url, headers=headers)
        return result.get("d", {})

    async def watch(self, changes: Dict[str, Any]) -> None:
        logger.info(f"SAP webhook received: {changes}")
        return None

    async def _refresh_access_token(self) -> None:
        await self.authenticate()