"""
Microsoft SharePoint connector.

Provides access to SharePoint sites and document libraries via Microsoft Graph API.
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


class SharePointConnector(BaseConnector):
    """
    Microsoft SharePoint connector.
    
    Provides access to SharePoint sites, lists, libraries, and items
    using Microsoft Graph API.
    """
    
    API_BASE_URL = "https://graph.microsoft.com/v1.0"
    
    def __init__(
        self,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ):
        """
        Initialize SharePoint connector.
        
        Args:
            tenant_id: Tenant identifier
            credentials: OAuth tokens
            config: Optional configuration (site_id, server_relative_url)
        """
        super().__init__(tenant_id, credentials, config)
        
        self.access_token = credentials.get("access_token", "")
        self.refresh_token = credentials.get("refresh_token", "")
        
        # SharePoint-specific configuration
        self.site_id = config.get("site_id") if config else None
        self.server_relative_url = config.get("server_relative_url") if config else None
        self.drive_id = config.get("drive_id") if config else None
        
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def capabilities(self) -> List[ConnectorCapability]:
        return [
            ConnectorCapability.READ,
            ConnectorCapability.WRITE,
            ConnectorCapability.MODIFY,
            ConnectorCapability.DELETE,
            ConnectorCapability.SEARCH,
        ]
    
    async def connect(self) -> ConnectorResult:
        """Establish connection to SharePoint."""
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
            if self.site_id:
                response = await self._client.get(f"/sites/{self.site_id}")
            elif self.server_relative_url:
                response = await self._client.get(
                    "/sites/root",
                    params={"filter": f"siteAddress eq '{self.server_relative_url}'"}
                )
            else:
                # Just verify auth works
                response = await self._client.get("/me")
            
            if response.status_code == 200:
                self._connected = True
                self._logger.info(f"Connected to SharePoint for tenant {self.tenant_id}")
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
            self._logger.error(f"SharePoint connection error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def disconnect(self) -> ConnectorResult:
        """Close connection to SharePoint."""
        if self._client:
            await self._client.aclose()
            self._client = None
        
        self._connected = False
        return ConnectorResult.success_result()
    
    async def read(
        self,
        resource: str,
        path: str = None,
        item_id: str = None,
        list_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Read from SharePoint - sites, lists, libraries, or items.
        
        Args:
            resource: 'site', 'list', 'library', 'item', 'file'
            path: Resource path
            item_id: Item ID
            list_id: List/library ID
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with resource data
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "site":
                return await self._read_site(item_id or path)
            elif resource == "list":
                return await self._read_list(item_id or list_id)
            elif resource == "library" or resource == "drive":
                return await self._read_library(list_id or self.drive_id)
            elif resource == "item":
                return await self._read_list_item(list_id, item_id)
            elif resource == "file":
                return await self._read_file(item_id, path)
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
                
        except Exception as e:
            self._logger.error(f"SharePoint read error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _read_site(self, site_id: Optional[str]) -> ConnectorResult:
        """Read site information."""
        if site_id:
            url = f"/sites/{site_id}"
        else:
            url = "/sites/root"
        
        response = await self._client.get(url)
        return self._process_response(response)
    
    async def _read_list(
        self,
        list_id: Optional[str]
    ) -> ConnectorResult:
        """Read list or all lists in site."""
        if not self.site_id:
            return ConnectorResult.error_result("Site ID not configured")
        
        if list_id:
            url = f"/sites/{self.site_id}/lists/{list_id}"
            response = await self._client.get(url)
        else:
            url = f"/sites/{self.site_id}/lists"
            response = await self._client.get(url)
        
        return self._process_response(response)
    
    async def _read_library(
        self,
        drive_id: Optional[str]
    ) -> ConnectorResult:
        """Read document library (drive)."""
        if not self.site_id:
            return ConnectorResult.error_result("Site ID not configured")
        
        if drive_id:
            url = f"/sites/{self.site_id}/drives/{drive_id}"
        else:
            url = f"/sites/{self.site_id}/drive"
        
        response = await self._client.get(url)
        return self._process_response(response)
    
    async def _read_list_item(
        self,
        list_id: Optional[str],
        item_id: Optional[str]
    ) -> ConnectorResult:
        """Read list item or items."""
        if not self.site_id or not list_id:
            return ConnectorResult.error_result("Site ID and List ID required")
        
        if item_id:
            url = f"/sites/{self.site_id}/lists/{list_id}/items/{item_id}"
            params = {}
            if self.config.get("expand_fields"):
                params["$expand"] = "fields"
            response = await self._client.get(url, params=params)
        else:
            url = f"/sites/{self.site_id}/lists/{list_id}/items"
            response = await self._client.get(url)
        
        return self._process_response(response)
    
    async def _read_file(
        self,
        item_id: Optional[str],
        path: Optional[str]
    ) -> ConnectorResult:
        """Read file content or metadata."""
        if not self.site_id:
            return ConnectorResult.error_result("Site ID not configured")
        
        if item_id:
            url = f"/sites/{self.site_id}/drive/items/{item_id}"
        elif path:
            encoded_path = path.replace("/", "%2F")
            url = f"/sites/{self.site_id}/drive/root:/{encoded_path}"
        else:
            return ConnectorResult.error_result("Must provide item_id or path")
        
        params = {}
        if self.config.get("properties"):
            params["$select"] = ",".join(self.config["properties"])
        
        response = await self._client.get(url, params=params)
        
        if response.status_code == 200:
            data = response.json()
            
            # Download content if requested
            if self.config.get("download") and data.get("@microsoft.graph.downloadUrl"):
                download_response = await self._client.get(
                    data["@microsoft.graph.downloadUrl"]
                )
                if download_response.status_code == 200:
                    return ConnectorResult.success_result(
                        data={
                            "metadata": data,
                            "content": download_response.content,
                        },
                        rate_limit_remaining=self._rate_limit_remaining,
                    )
            
            return ConnectorResult.success_result(
                data=data,
                rate_limit_remaining=self._rate_limit_remaining,
            )
        
        return self._process_response(response)
    
    async def write(
        self,
        resource: str,
        data: Any,
        path: str = None,
        list_id: str = None,
        parent_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Create items or upload files to SharePoint.
        
        Args:
            resource: 'item', 'file'
            data: Item data or file content
            path: Destination path
            list_id: List ID for items
            parent_id: Parent folder ID for files
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with created resource
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "item":
                return await self._create_list_item(list_id, data)
            elif resource == "file":
                return await self._upload_file(path, parent_id, data, kwargs)
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
                
        except Exception as e:
            self._logger.error(f"SharePoint write error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _create_list_item(
        self,
        list_id: Optional[str],
        data: Dict[str, Any]
    ) -> ConnectorResult:
        """Create a new list item."""
        if not self.site_id or not list_id:
            return ConnectorResult.error_result("Site ID and List ID required")
        
        url = f"/sites/{self.site_id}/lists/{list_id}/items"
        
        # SharePoint list item needs to be wrapped in 'fields'
        payload = {"fields": data}
        
        response = await self._client.post(url, json=payload)
        
        if response.status_code == 201:
            return ConnectorResult.success_result(data=response.json())
        
        return self._handle_error_response(response)
    
    async def _upload_file(
        self,
        path: Optional[str],
        parent_id: Optional[str],
        data: Any,
        kwargs: Dict
    ) -> ConnectorResult:
        """Upload file to document library."""
        if not self.site_id:
            return ConnectorResult.error_result("Site ID not configured")
        
        if parent_id:
            url = f"/sites/{self.site_id}/drives/{self.drive_id or 'root'}/items/{parent_id}:/{kwargs.get('name', 'file')}:/content"
        elif path:
            encoded_path = path.replace("/", "%2F")
            url = f"/sites/{self.site_id}/drive/root:/{encoded_path}:/content"
        else:
            return ConnectorResult.error_result("Must provide path or parent_id")
        
        headers = {
            "Content-Type": kwargs.get("content_type", "application/octet-stream"),
        }
        
        if not kwargs.get("overwrite", True):
            headers["If-None-Match"] = "*"
        
        if isinstance(data, dict):
            response = await self._client.put(url, json=data, headers=headers)
        else:
            response = await self._client.request("PUT", url, content=data, headers=headers)
        
        if response.status_code in (200, 201):
            return ConnectorResult.success_result(data=response.json())
        
        return self._handle_error_response(response)
    
    async def modify(
        self,
        resource: str,
        resource_id: str,
        data: Dict[str, Any],
        list_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Update list item or file properties.
        
        Args:
            resource: Resource type
            resource_id: Resource identifier
            data: Update data
            list_id: List ID for items
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with updated resource
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "item":
                if not self.site_id or not list_id:
                    return ConnectorResult.error_result("Site ID and List ID required")
                
                url = f"/sites/{self.site_id}/lists/{list_id}/items/{resource_id}"
                payload = {"fields": data}
                response = await self._client.patch(url, json=payload)
            elif resource == "file":
                if not self.site_id:
                    return ConnectorResult.error_result("Site ID not configured")
                
                url = f"/sites/{self.site_id}/drive/items/{resource_id}"
                response = await self._client.patch(url, json=data)
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
            
            if response.status_code == 200:
                return ConnectorResult.success_result(data=response.json())
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"SharePoint modify error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def delete(
        self,
        resource: str,
        resource_id: str,
        list_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Delete list item or file.
        
        Args:
            resource: Resource type
            resource_id: Resource identifier
            list_id: List ID for items
            **kwargs: Additional options
            
        Returns:
            ConnectorResult indicating success or failure
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if resource == "item":
                if not self.site_id or not list_id:
                    return ConnectorResult.error_result("Site ID and List ID required")
                
                url = f"/sites/{self.site_id}/lists/{list_id}/items/{resource_id}"
            elif resource == "file":
                if not self.site_id:
                    return ConnectorResult.error_result("Site ID not configured")
                
                url = f"/sites/{self.site_id}/drive/items/{resource_id}"
            else:
                return ConnectorResult.error_result(f"Unsupported resource: {resource}")
            
            response = await self._client.delete(url)
            
            if response.status_code == 204:
                return ConnectorResult.success_result()
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"SharePoint delete error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def refresh_token(self) -> ConnectorResult:
        """Refresh access token."""
        try:
            from core.auth.microsoft import MicrosoftOAuthHandler
            from app.config import get_settings
            
            settings = get_settings()
            handler = MicrosoftOAuthHandler(
                client_id=settings.microsoft.microsoft_client_id,
                client_secret=settings.microsoft.microsoft_client_secret,
                tenant_id=settings.microsoft.microsoft_tenant_id,
                redirect_uri=settings.microsoft.microsoft_redirect_uri,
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
            self._logger.error(f"SharePoint token refresh error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def search(
        self,
        query: str,
        **kwargs
    ) -> ConnectorResult:
        """
        Search for items in SharePoint.
        
        Args:
            query: Search query
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with matching items
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        if not self.site_id:
            return ConnectorResult.error_result("Site ID not configured")
        
        try:
            url = f"/sites/{self.site_id}/drive/root/search(q='{query}')"
            
            response = await self._client.get(url)
            
            if response.status_code == 200:
                data = response.json()
                return ConnectorResult.success_result(
                    data=data.get("value", []),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"SharePoint search error: {e}")
            return ConnectorResult.error_result(str(e))
    
    def _process_response(self, response: httpx.Response) -> ConnectorResult:
        """Process HTTP response."""
        self._parse_rate_limit_headers(dict(response.headers))
        
        if response.status_code == 200:
            data = response.json()
            if "value" in data:
                return ConnectorResult.success_result(
                    data=data["value"],
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            return ConnectorResult.success_result(
                data=data,
                rate_limit_remaining=self._rate_limit_remaining,
            )
        elif response.status_code == 401:
            return ConnectorResult.error_result("Authentication expired")
        elif response.status_code == 429:
            retry_after = int(response.headers.get("Retry-After", 60))
            return ConnectorResult.error_result(
                "Rate limit exceeded",
                retry_after=retry_after,
            )
        else:
            return ConnectorResult.error_result(
                f"Request failed: {response.status_code}"
            )
    
    def _handle_error_response(self, response: httpx.Response) -> ConnectorResult:
        """Handle error response."""
        self._parse_rate_limit_headers(dict(response.headers))
        
        if response.status_code == 429:
            retry_after = int(response.headers.get("Retry-After", 60))
            return ConnectorResult.error_result(
                "Rate limit exceeded",
                retry_after=retry_after,
            )
        
        try:
            error_data = response.json()
            error_message = error_data.get("error", {}).get("message", "Unknown error")
        except Exception:
            error_message = f"Request failed: {response.status_code}"
        
        return ConnectorResult.error_result(error_message)