"""
HubSpot connector.

Provides access to HubSpot CRM data via HubSpot API.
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


class HubSpotConnector(BaseConnector):
    """
    HubSpot connector.
    
    Provides read and write operations for HubSpot CRM objects
    using the HubSpot API.
    """
    
    API_BASE_URL = "https://api.hubapi.com"
    
    def __init__(
        self,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ):
        """
        Initialize HubSpot connector.
        
        Args:
            tenant_id: Tenant identifier
            credentials: OAuth tokens (access_token)
            config: Optional configuration
        """
        super().__init__(tenant_id, credentials, config)
        
        self.access_token = credentials.get("access_token", "")
        self.portal_id = credentials.get("portal_id", "")
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def capabilities(self) -> List[ConnectorCapability]:
        return [
            ConnectorCapability.READ,
            ConnectorCapability.WRITE,
        ]
    
    async def connect(self) -> ConnectorResult:
        """Establish connection to HubSpot."""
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
            response = await self._client.get("/crm/v3/pipelines")
            
            if response.status_code == 200:
                self._connected = True
                self._logger.info(f"Connected to HubSpot for tenant {self.tenant_id}")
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
            self._logger.error(f"HubSpot connection error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def disconnect(self) -> ConnectorResult:
        """Close connection to HubSpot."""
        if self._client:
            await self._client.aclose()
            self._client = None
        
        self._connected = False
        return ConnectorResult.success_result()
    
    async def read(
        self,
        resource: str,
        object_type: str = None,
        object_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Read from HubSpot - objects, records, or search results.
        
        Args:
            resource: 'object', 'record', 'search'
            object_type: HubSpot object type (e.g., 'contacts', 'companies')
            object_id: Record ID
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with data
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "record" and object_type and object_id:
                return await self._get_record(object_type, object_id, kwargs)
            elif resource == "objects" and object_type:
                return await self._list_records(object_type, kwargs)
            elif resource == "search" and object_type:
                return await self._search(object_type, kwargs)
            else:
                return ConnectorResult.error_result("Invalid resource parameters")
                
        except Exception as e:
            self._logger.error(f"HubSpot read error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _get_record(
        self,
        object_type: str,
        object_id: str,
        kwargs: Dict
    ) -> ConnectorResult:
        """Get a single record by ID."""
        url = f"/crm/v3/objects/{object_type}/{object_id}"
        
        params = {}
        if kwargs.get("properties"):
            params["properties"] = ",".join(kwargs["properties"]) if isinstance(kwargs["properties"], list) else kwargs["properties"]
        
        response = await self._client.get(url, params=params)
        
        if response.status_code == 200:
            return ConnectorResult.success_result(
                data=response.json(),
                rate_limit_remaining=self._parse_rate_limit(response.headers),
            )
        elif response.status_code == 404:
            return ConnectorResult.error_result("Record not found")
        
        return self._handle_error_response(response)
    
    async def _list_records(self, object_type: str, kwargs: Dict) -> ConnectorResult:
        """List records of an object type."""
        url = f"/crm/v3/objects/{object_type}"
        
        params = {
            "limit": kwargs.get("limit", 100),
        }
        
        if kwargs.get("properties"):
            params["properties"] = ",".join(kwargs["properties"]) if isinstance(kwargs["properties"], list) else kwargs["properties"]
        if kwargs.get("after"):
            params["after"] = kwargs["after"]
        
        response = await self._client.get(url, params=params)
        
        if response.status_code == 200:
            data = response.json()
            return ConnectorResult.success_result(
                data={
                    "results": data.get("results", []),
                    "paging": data.get("paging"),
                    "total": data.get("total"),
                },
                rate_limit_remaining=self._parse_rate_limit(response.headers),
            )
        
        return self._handle_error_response(response)
    
    async def _search(self, object_type: str, kwargs: Dict) -> ConnectorResult:
        """Search for records."""
        url = f"/crm/v3/objects/{object_type}/search"
        
        payload = {
            "limit": kwargs.get("limit", 100),
        }
        
        if kwargs.get("filter_groups"):
            payload["filterGroups"] = kwargs["filter_groups"]
        if kwargs.get("sort"):
            payload["sorts"] = kwargs["sort"]
        if kwargs.get("properties"):
            payload["properties"] = kwargs["properties"] if isinstance(kwargs["properties"], list) else [kwargs["properties"]]
        
        response = await self._client.post(url, json=payload)
        
        if response.status_code == 200:
            data = response.json()
            return ConnectorResult.success_result(
                data={
                    "results": data.get("results", []),
                    "paging": data.get("paging"),
                    "total": data.get("total"),
                },
                rate_limit_remaining=self._parse_rate_limit(response.headers),
            )
        
        return self._handle_error_response(response)
    
    async def write(
        self,
        resource: str,
        data: Dict[str, Any],
        object_type: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Create new HubSpot record.
        
        Args:
            resource: 'record'
            data: Record data
            object_type: HubSpot object type
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with created record info
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        if not object_type:
            return ConnectorResult.error_result("object_type required")
        
        self._update_activity()
        
        try:
            url = f"/crm/v3/objects/{object_type}"
            
            payload = {"properties": data}
            
            response = await self._client.post(url, json=payload)
            
            if response.status_code == 201:
                result_data = response.json()
                return ConnectorResult.success_result(
                    data={
                        "id": result_data.get("id"),
                        "properties": result_data.get("properties"),
                    },
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"HubSpot write error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def modify(
        self,
        resource: str,
        resource_id: str,
        data: Dict[str, Any],
        object_type: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Update existing HubSpot record.
        
        Args:
            resource: Resource type
            resource_id: Record ID
            data: Update data
            object_type: HubSpot object type
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with update result
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        if not object_type:
            return ConnectorResult.error_result("object_type required")
        
        self._update_activity()
        
        try:
            url = f"/crm/v3/objects/{object_type}/{resource_id}"
            
            payload = {"properties": data}
            
            response = await self._client.patch(url, json=payload)
            
            if response.status_code == 200:
                return ConnectorResult.success_result(
                    data=response.json(),
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"HubSpot modify error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def delete(
        self,
        resource: str,
        resource_id: str,
        object_type: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Delete HubSpot record.
        
        Args:
            resource: Resource type
            resource_id: Record ID
            object_type: HubSpot object type
            **kwargs: Additional options
            
        Returns:
            ConnectorResult indicating success or failure
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        if not object_type:
            return ConnectorResult.error_result("object_type required")
        
        self._update_activity()
        
        try:
            url = f"/crm/v3/objects/{object_type}/{resource_id}"
            
            response = await self._client.delete(url)
            
            if response.status_code == 204:
                return ConnectorResult.success_result()
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"HubSpot delete error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def refresh_token(self) -> ConnectorResult:
        """Refresh access token."""
        try:
            from app.config import get_settings
            
            settings = get_settings()
            
            data = {
                "grant_type": "refresh_token",
                "client_id": settings.hubspot.hubspot_client_id,
                "client_secret": settings.hubspot.hubspot_client_secret,
                "refresh_token": self.refresh_token,
            }
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    "https://api.hubapi.com/oauth/v1/token",
                    data=data,
                )
            
            if response.status_code == 200:
                token_data = response.json()
                self.access_token = token_data.get("access_token", "")
                
                return ConnectorResult.success_result(
                    data={"access_token": self.access_token}
                )
            else:
                return ConnectorResult.error_result("Token refresh failed")
                
        except Exception as e:
            self._logger.error(f"HubSpot token refresh error: {e}")
            return ConnectorResult.error_result(str(e))
    
    def _parse_rate_limit(self, headers: Dict) -> Optional[int]:
        """Parse rate limit from response headers."""
        if "X-HubSpot-Rate-Limit-Daily-Remaining" in headers:
            try:
                return int(headers["X-HubSpot-Rate-Limit-Daily-Remaining"])
            except (ValueError, TypeError):
                pass
        return None
    
    def _handle_error_response(self, response: httpx.Response) -> ConnectorResult:
        """Handle error response."""
        try:
            data = response.json()
            if "message" in data:
                return ConnectorResult.error_result(data["message"])
            elif "error" in data:
                return ConnectorResult.error_result(data["error"])
        except Exception:
            pass
        
        return ConnectorResult.error_result(f"Request failed: {response.status_code}")