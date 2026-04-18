"""
Salesforce connector.

Provides access to Salesforce CRM data via Salesforce REST API.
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


class SalesforceConnector(BaseConnector):
    """
    Salesforce connector.
    
    Provides read, write, modify, and delete operations for
    Salesforce objects using the REST API.
    """
    
    API_VERSION = "v59.0"
    
    def __init__(
        self,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ):
        """
        Initialize Salesforce connector.
        
        Args:
            tenant_id: Tenant identifier
            credentials: OAuth tokens (access_token, refresh_token, instance_url)
            config: Optional configuration
        """
        super().__init__(tenant_id, credentials, config)
        
        self.access_token = credentials.get("access_token", "")
        self.refresh_token = credentials.get("refresh_token", "")
        self.instance_url = credentials.get("instance_url", "")
        self.api_version = config.get("api_version", self.API_VERSION) if config else self.API_VERSION
        
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def capabilities(self) -> List[ConnectorCapability]:
        return [
            ConnectorCapability.READ,
            ConnectorCapability.WRITE,
            ConnectorCapability.MODIFY,
            ConnectorCapability.DELETE,
        ]
    
    async def connect(self) -> ConnectorResult:
        """Establish connection to Salesforce."""
        try:
            if not self.instance_url:
                return ConnectorResult.error_result("instance_url not configured")
            
            self._client = httpx.AsyncClient(
                base_url=f"{self.instance_url}/services/data/{self.api_version}",
                headers={
                    "Authorization": f"Bearer {self.access_token}",
                    "Content-Type": "application/json",
                },
                timeout=self.config.get("timeout_seconds", 30),
            )
            
            # Verify connection
            response = await self._client.get("/limits")
            
            if response.status_code == 200:
                self._connected = True
                self._logger.info(f"Connected to Salesforce for tenant {self.tenant_id}")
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
            self._logger.error(f"Salesforce connection error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def disconnect(self) -> ConnectorResult:
        """Close connection to Salesforce."""
        if self._client:
            await self._client.aclose()
            self._client = None
        
        self._connected = False
        return ConnectorResult.success_result()
    
    async def read(
        self,
        resource: str,
        resource_id: str = None,
        sobject: str = None,
        query: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Read from Salesforce - objects, records, or query results.
        
        Args:
            resource: 'sobject', 'record', 'query', 'recent'
            resource_id: Record ID
            sobject: Salesforce object type (e.g., 'Account', 'Contact')
            query: SOQL query string
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with data
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "query" and query:
                return await self._execute_query(query, kwargs)
            elif resource == "sobject" and sobject:
                if resource_id:
                    return await self._get_record(sobject, resource_id, kwargs)
                else:
                    return await self._list_records(sobject, kwargs)
            elif resource == "recent":
                return await self._get_recent(kwargs)
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
                
        except Exception as e:
            self._logger.error(f"Salesforce read error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _execute_query(self, query: str, kwargs: Dict) -> ConnectorResult:
        """Execute SOQL query."""
        import urllib.parse
        
        encoded_query = urllib.parse.quote_plus(query)
        url = f"/query?q={encoded_query}"
        
        params = {}
        if kwargs.get("limit"):
            url += f"&limit={kwargs['limit']}"
        
        response = await self._client.get(url)
        
        if response.status_code == 200:
            data = response.json()
            return ConnectorResult.success_result(
                data={
                    "records": data.get("records", []),
                    "totalSize": data.get("totalSize"),
                    "done": data.get("done"),
                    "nextRecordsUrl": data.get("nextRecordsUrl"),
                },
                rate_limit_remaining=self._parse_rate_limit(response.headers),
            )
        
        return self._handle_error_response(response)
    
    async def _get_record(
        self,
        sobject: str,
        record_id: str,
        kwargs: Dict
    ) -> ConnectorResult:
        """Get a single record by ID."""
        fields = kwargs.get("fields")
        url = f"/sobjects/{sobject}/{record_id}"
        
        if fields:
            url += f"?fields={','.join(fields) if isinstance(fields, list) else fields}"
        
        response = await self._client.get(url)
        
        if response.status_code == 200:
            return ConnectorResult.success_result(
                data=response.json(),
                rate_limit_remaining=self._parse_rate_limit(response.headers),
            )
        elif response.status_code == 404:
            return ConnectorResult.error_result("Record not found")
        
        return self._handle_error_response(response)
    
    async def _list_records(self, sobject: str, kwargs: Dict) -> ConnectorResult:
        """List records of an object type."""
        url = f"/sobjects/{sobject}"
        
        params = {}
        if kwargs.get("fields"):
            params["fields"] = ",".join(kwargs["fields"]) if isinstance(kwargs["fields"], list) else kwargs["fields"]
        if kwargs.get("where"):
            params["where"] = kwargs["where"]
        if kwargs.get("order_by"):
            params["orderBy"] = kwargs["order_by"]
        if kwargs.get("limit"):
            params["limit"] = kwargs["limit"]
        
        # Use query endpoint for more complex queries
        if params:
            where_clause = params.get("where", "")
            order_clause = f" ORDER BY {params['orderBy']}" if params.get("orderBy") else ""
            limit_clause = f" LIMIT {params['limit']}" if params.get("limit") else ""
            fields_clause = params.get("fields", "*")
            
            query = f"SELECT {fields_clause} FROM {sobject} WHERE {where_clause}{order_clause}{limit_clause}"
            return await self._execute_query(query, kwargs)
        
        response = await self._client.get(url)
        
        if response.status_code == 200:
            data = response.json()
            return ConnectorResult.success_result(
                data=data,
                rate_limit_remaining=self._parse_rate_limit(response.headers),
            )
        
        return self._handle_error_response(response)
    
    async def _get_recent(self, kwargs: Dict) -> ConnectorResult:
        """Get recently accessed records."""
        limit = kwargs.get("limit", 200)
        url = f"/query?q=SELECT+Id,Name,Type+FROM+RecentlyViewed+LIMIT+{limit}"
        
        response = await self._client.get(url)
        
        if response.status_code == 200:
            data = response.json()
            return ConnectorResult.success_result(
                data=data.get("records", []),
                rate_limit_remaining=self._parse_rate_limit(response.headers),
            )
        
        return self._handle_error_response(response)
    
    async def write(
        self,
        resource: str,
        data: Dict[str, Any],
        sobject: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Create new Salesforce record.
        
        Args:
            resource: 'record'
            data: Record data
            sobject: Salesforce object type
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with created record info
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        if not sobject:
            return ConnectorResult.error_result("sobject required")
        
        self._update_activity()
        
        try:
            url = f"/sobjects/{sobject}"
            
            response = await self._client.post(url, json=data)
            
            if response.status_code == 201:
                result_data = response.json()
                return ConnectorResult.success_result(
                    data={
                        "id": result_data.get("id"),
                        "success": result_data.get("success"),
                    },
                    rate_limit_remaining=self._parse_rate_limit(response.headers),
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Salesforce write error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def modify(
        self,
        resource: str,
        resource_id: str,
        data: Dict[str, Any],
        sobject: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Update existing Salesforce record.
        
        Args:
            resource: Resource type
            resource_id: Record ID
            data: Update data
            sobject: Salesforce object type
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with update result
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        if not sobject:
            return ConnectorResult.error_result("sobject required")
        
        self._update_activity()
        
        try:
            url = f"/sobjects/{sobject}/{resource_id}"
            
            response = await self._client.patch(url, json=data)
            
            if response.status_code == 204:
                return ConnectorResult.success_result(
                    data={"id": resource_id, "success": True},
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Salesforce modify error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def delete(
        self,
        resource: str,
        resource_id: str,
        sobject: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Delete Salesforce record.
        
        Args:
            resource: Resource type
            resource_id: Record ID
            sobject: Salesforce object type
            **kwargs: Additional options
            
        Returns:
            ConnectorResult indicating success or failure
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        if not sobject:
            return ConnectorResult.error_result("sobject required")
        
        self._update_activity()
        
        try:
            url = f"/sobjects/{sobject}/{resource_id}"
            
            response = await self._client.delete(url)
            
            if response.status_code == 204:
                return ConnectorResult.success_result()
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Salesforce delete error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def refresh_token(self) -> ConnectorResult:
        """Refresh access token."""
        try:
            from app.config import get_settings
            
            settings = get_settings()
            
            # Salesforce token refresh
            data = {
                "grant_type": "refresh_token",
                "client_id": settings.salesforce.salesforce_client_id,
                "client_secret": settings.salesforce.salesforce_client_secret,
                "refresh_token": self.refresh_token,
            }
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                login_url = settings.salesforce.salesforce_login_url
                response = await client.post(
                    f"{login_url}/services/oauth2/token",
                    data=data,
                )
            
            if response.status_code == 200:
                token_data = response.json()
                self.access_token = token_data.get("access_token", "")
                self.instance_url = token_data.get("instance_url", "")
                
                return ConnectorResult.success_result(
                    data={
                        "access_token": self.access_token,
                        "instance_url": self.instance_url,
                    }
                )
            else:
                return ConnectorResult.error_result("Token refresh failed")
                
        except Exception as e:
            self._logger.error(f"Salesforce token refresh error: {e}")
            return ConnectorResult.error_result(str(e))
    
    def _parse_rate_limit(self, headers: Dict) -> Optional[int]:
        """Parse rate limit from response headers."""
        if "X-Salesforce-Limit-Info" in headers:
            try:
                # Format: "remaining=45;apirequests"
                remaining = headers["X-Salesforce-Limit-Info"].split(";")[0]
                return int(remaining.replace("remaining=", ""))
            except (ValueError, IndexError):
                pass
        return None
    
    def _handle_error_response(self, response: httpx.Response) -> ConnectorResult:
        """Handle error response."""
        try:
            data = response.json()
            if "[{" in str(data):
                # Batch error response
                errors = data[0].get("errorCode", "Unknown error")
                return ConnectorResult.error_result(errors)
            elif "error" in data:
                error_code = data["error"]
                error_description = data.get("error_description", "Unknown error")
                return ConnectorResult.error_result(f"{error_code}: {error_description}")
        except Exception:
            pass
        
        return ConnectorResult.error_result(f"Request failed: {response.status_code}")