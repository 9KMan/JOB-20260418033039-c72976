"""
SAP S/4HANA connector.

Provides access to SAP business data via OData API.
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


class SAPConnector(BaseConnector):
    """
    SAP S/4HANA connector.
    
    Provides read and write operations for SAP business objects
    using the OData API.
    """
    
    def __init__(
        self,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ):
        """
        Initialize SAP connector.
        
        Args:
            tenant_id: Tenant identifier
            credentials: OAuth tokens (access_token, refresh_token) or basic auth
            config: Optional configuration (base_url, client_id, client_secret)
        """
        super().__init__(tenant_id, credentials, config)
        
        self.access_token = credentials.get("access_token", "")
        self.refresh_token = credentials.get("refresh_token", "")
        self.base_url = config.get("base_url", "") if config else ""
        self.client_id = config.get("client_id", "") if config else ""
        self.client_secret = config.get("client_secret", "") if config else ""
        
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def capabilities(self) -> List[ConnectorCapability]:
        return [
            ConnectorCapability.READ,
            ConnectorCapability.WRITE,
        ]
    
    async def connect(self) -> ConnectorResult:
        """Establish connection to SAP."""
        try:
            if not self.base_url:
                return ConnectorResult.error_result("base_url not configured")
            
            # Determine auth method
            headers = {}
            if self.access_token:
                headers["Authorization"] = f"Bearer {self.access_token}"
            
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=self.config.get("timeout_seconds", 30),
            )
            
            # Verify connection with a simple metadata request
            response = await self._client.get("/sap/opu/odata/sap/")
            
            if response.status_code in (200, 401):
                # 401 is ok - means we reached the endpoint, just need valid auth
                self._connected = True
                self._logger.info(f"Connected to SAP for tenant {self.tenant_id}")
                return ConnectorResult.success_result()
            else:
                return ConnectorResult.error_result(
                    f"Connection failed: {response.status_code}"
                )
                
        except Exception as e:
            self._logger.error(f"SAP connection error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def disconnect(self) -> ConnectorResult:
        """Close connection to SAP."""
        if self._client:
            await self._client.aclose()
            self._client = None
        
        self._connected = False
        return ConnectorResult.success_result()
    
    async def read(
        self,
        resource: str,
        entity_set: str = None,
        entity_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Read from SAP - entity sets or individual entities.
        
        Args:
            resource: 'entity' or 'entity_set'
            entity_set: OData entity set name (e.g., 'BusinessPartner')
            entity_id: Entity key (can be composite like 'ID1,ID2')
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with data
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if not entity_set:
                return ConnectorResult.error_result("entity_set required")
            
            if resource == "entity" and entity_id:
                return await self._get_entity(entity_set, entity_id, kwargs)
            else:
                return await self._query_entity_set(entity_set, kwargs)
                
        except Exception as e:
            self._logger.error(f"SAP read error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _get_entity(
        self,
        entity_set: str,
        entity_id: str,
        kwargs: Dict
    ) -> ConnectorResult:
        """Get a single entity by key."""
        url = f"{entity_set}({entity_id})"
        
        params = {}
        if kwargs.get("properties"):
            params["$select"] = ",".join(kwargs["properties"]) if isinstance(kwargs["properties"], list) else kwargs["properties"]
        if kwargs.get("expand"):
            params["$expand"] = ",".join(kwargs["expand"]) if isinstance(kwargs["expand"], list) else kwargs["expand"]
        
        response = await self._client.get(url, params=params)
        
        if response.status_code == 200:
            return ConnectorResult.success_result(
                data=response.json(),
                rate_limit_remaining=self._rate_limit_remaining,
            )
        elif response.status_code == 404:
            return ConnectorResult.error_result("Entity not found")
        
        return self._handle_error_response(response)
    
    async def _query_entity_set(self, entity_set: str, kwargs: Dict) -> ConnectorResult:
        """Query an entity set with filters."""
        url = entity_set
        
        params = {}
        if kwargs.get("properties"):
            params["$select"] = ",".join(kwargs["properties"]) if isinstance(kwargs["properties"], list) else kwargs["properties"]
        if kwargs.get("filter"):
            params["$filter"] = kwargs["filter"]
        if kwargs.get("order_by"):
            params["$orderby"] = kwargs["order_by"]
        if kwargs.get("top"):
            params["$top"] = kwargs["top"]
        if kwargs.get("skip"):
            params["$skip"] = kwargs["skip"]
        if kwargs.get("expand"):
            params["$expand"] = ",".join(kwargs["expand"]) if isinstance(kwargs["expand"], list) else kwargs["expand"]
        if kwargs.get("count"):
            params["$count"] = "true"
        
        response = await self._client.get(url, params=params)
        
        if response.status_code == 200:
            data = response.json()
            
            # OData response format
            results = data.get("d", {}).get("results", [])
            if not results and "d" in data:
                results = [data["d"]] if data["d"] else []
            
            return ConnectorResult.success_result(
                data={
                    "results": results,
                    "count": data.get("d", {}).get("__count"),
                    "next_link": data.get("d", {}).get("__next"),
                },
                rate_limit_remaining=self._rate_limit_remaining,
            )
        
        return self._handle_error_response(response)
    
    async def write(
        self,
        resource: str,
        data: Dict[str, Any],
        entity_set: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Create new SAP entity.
        
        Args:
            resource: 'entity'
            data: Entity data
            entity_set: OData entity set name
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with created entity info
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        if not entity_set:
            return ConnectorResult.error_result("entity_set required")
        
        self._update_activity()
        
        try:
            headers = {}
            if kwargs.get("if_match"):
                headers["If-Match"] = kwargs["if_match"]
            
            response = await self._client.post(
                entity_set,
                json=data,
                headers=headers,
            )
            
            if response.status_code == 201:
                result_data = response.json()
                return ConnectorResult.success_result(
                    data=result_data.get("d", result_data),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"SAP write error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def modify(
        self,
        resource: str,
        resource_id: str,
        data: Dict[str, Any],
        entity_set: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Update existing SAP entity.
        
        Args:
            resource: Resource type
            resource_id: Entity key
            data: Update data
            entity_set: OData entity set name
            **kwargs: Additional options (if_match for optimistic locking)
            
        Returns:
            ConnectorResult with update result
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        if not entity_set:
            return ConnectorResult.error_result("entity_set required")
        
        self._update_activity()
        
        try:
            url = f"{entity_set}({resource_id})"
            
            headers = {}
            if kwargs.get("if_match"):
                headers["If-Match"] = kwargs["if_match"]
            elif kwargs.get("match_mode") == "optimistic":
                # Would need to fetch current ETag first
                pass
            
            response = await self._client.patch(
                url,
                json=data,
                headers=headers,
            )
            
            if response.status_code == 200:
                result_data = response.json()
                return ConnectorResult.success_result(
                    data=result_data.get("d", result_data),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"SAP modify error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def delete(
        self,
        resource: str,
        resource_id: str,
        entity_set: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Delete SAP entity.
        
        Args:
            resource: Resource type
            resource_id: Entity key
            entity_set: OData entity set name
            **kwargs: Additional options
            
        Returns:
            ConnectorResult indicating success or failure
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        if not entity_set:
            return ConnectorResult.error_result("entity_set required")
        
        self._update_activity()
        
        try:
            url = f"{entity_set}({resource_id})"
            
            headers = {}
            if kwargs.get("if_match"):
                headers["If-Match"] = kwargs["if_match"]
            
            response = await self._client.delete(url, headers=headers)
            
            if response.status_code in (200, 204):
                return ConnectorResult.success_result()
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"SAP delete error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def refresh_token(self) -> ConnectorResult:
        """Refresh OAuth access token."""
        try:
            from app.config import get_settings
            
            settings = get_settings()
            
            data = {
                "grant_type": "refresh_token",
                "client_id": self.client_id or settings.sap.sap_client_id,
                "client_secret": self.client_secret or settings.sap.sap_client_secret,
                "refresh_token": self.refresh_token,
            }
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    settings.sap.sap_token_url,
                    data=data,
                )
            
            if response.status_code == 200:
                token_data = response.json()
                self.access_token = token_data.get("access_token", "")
                if token_data.get("refresh_token"):
                    self.refresh_token = token_data.get("refresh_token")
                
                # Update client headers
                self._client.headers["Authorization"] = f"Bearer {self.access_token}"
                
                return ConnectorResult.success_result(
                    data={"access_token": self.access_token}
                )
            else:
                return ConnectorResult.error_result("Token refresh failed")
                
        except Exception as e:
            self._logger.error(f"SAP token refresh error: {e}")
            return ConnectorResult.error_result(str(e))
    
    def _handle_error_response(self, response: httpx.Response) -> ConnectorResult:
        """Handle error response."""
        try:
            data = response.json()
            error_message = data.get("error", {}).get("message", {}).get("value", "Unknown error")
            return ConnectorResult.error_result(error_message)
        except Exception:
            pass
        
        return ConnectorResult.error_result(f"Request failed: {response.status_code}")