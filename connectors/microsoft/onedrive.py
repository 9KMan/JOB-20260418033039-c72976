"""
Microsoft OneDrive connector.

Provides access to OneDrive files and folders via Microsoft Graph API.
"""

import logging
from typing import Any, Dict, List, Optional

import httpx

from connectors.base import (
    BaseConnector,
    ConnectorCapability,
    ConnectorResult,
    ConnectorHealth,
)


logger = logging.getLogger(__name__)


class OneDriveConnector(BaseConnector):
    """
    Microsoft OneDrive connector.
    
    Provides read, write, modify, and delete operations for
    OneDrive files and folders using Microsoft Graph API.
    """
    
    API_BASE_URL = "https://graph.microsoft.com/v1.0"
    
    def __init__(
        self,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ):
        """
        Initialize OneDrive connector.
        
        Args:
            tenant_id: Tenant identifier
            credentials: OAuth tokens (access_token, refresh_token)
            config: Optional configuration
        """
        super().__init__(tenant_id, credentials, config)
        
        self.access_token = credentials.get("access_token", "")
        self.refresh_token = credentials.get("refresh_token", "")
        self.site_id = config.get("site_id") if config else None
        self.drive_id = config.get("drive_id") if config else None
        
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
        """Establish connection to OneDrive."""
        try:
            self._client = httpx.AsyncClient(
                base_url=self.API_BASE_URL,
                headers={
                    "Authorization": f"Bearer {self.access_token}",
                    "Content-Type": "application/json",
                },
                timeout=self.config.get("timeout_seconds", 30),
            )
            
            # Verify connection with a simple API call
            response = await self._client.get("/me")
            
            if response.status_code == 200:
                self._connected = True
                self._logger.info(f"Connected to OneDrive for tenant {self.tenant_id}")
                return ConnectorResult.success_result()
            elif response.status_code == 401:
                # Token expired, try refresh
                refresh_result = await self.refresh_token()
                if refresh_result.success:
                    # Retry connection with new token
                    return await self.connect()
                return ConnectorResult.error_result("Authentication failed")
            else:
                return ConnectorResult.error_result(
                    f"Connection failed: {response.status_code}"
                )
                
        except Exception as e:
            self._logger.error(f"OneDrive connection error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def disconnect(self) -> ConnectorResult:
        """Close connection to OneDrive."""
        if self._client:
            await self._client.aclose()
            self._client = None
        
        self._connected = False
        self._logger.info(f"Disconnected from OneDrive for tenant {self.tenant_id}")
        return ConnectorResult.success_result()
    
    async def read(
        self,
        resource: str,
        path: str = None,
        item_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Read file or folder from OneDrive.
        
        Args:
            resource: 'file' or 'folder'
            path: Path to item (e.g., '/Documents/report.pdf')
            item_id: Alternative to path - item ID
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with file data or contents
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            # Determine endpoint
            if item_id:
                url = f"/me/drive/items/{item_id}"
            elif path:
                # Encode path for URL
                encoded_path = path.replace("/", "%2F")
                url = f"/me/drive/root:/{encoded_path}:"
            else:
                return ConnectorResult.error_result("Must provide path or item_id")
            
            # Add query parameters
            params = {}
            if kwargs.get("properties"):
                params["select"] = ",".join(kwargs["properties"])
            
            response = await self._client.get(url, params=params)
            
            self._parse_rate_limit_headers(dict(response.headers))
            
            if response.status_code == 200:
                data = response.json()
                
                # If downloading content
                if kwargs.get("download") and data.get("@microsoft.graph.downloadUrl"):
                    download_response = await self._client.get(
                        data["@microsoft.graph.downloadUrl"]
                    )
                    if download_response.status_code == 200:
                        return ConnectorResult.success_result(
                            data=download_response.content,
                            rate_limit_remaining=self._rate_limit_remaining,
                        )
                
                return ConnectorResult.success_result(
                    data=data,
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            elif response.status_code == 404:
                return ConnectorResult.error_result("File not found")
            elif response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", 60))
                return ConnectorResult.error_result(
                    "Rate limit exceeded",
                    retry_after=retry_after,
                )
            else:
                return ConnectorResult.error_result(
                    f"Read failed: {response.status_code}"
                )
                
        except Exception as e:
            self._logger.error(f"OneDrive read error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def write(
        self,
        resource: str,
        data: Any,
        path: str = None,
        parent_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Upload file to OneDrive.
        
        Args:
            resource: 'file'
            data: File content (bytes or dict for simple upload)
            path: Destination path (e.g., '/Documents/new-file.pdf')
            parent_id: Alternative to path - parent folder ID
            **kwargs: Additional options like 'overwrite'
            
        Returns:
            ConnectorResult with created file metadata
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            # Determine upload URL
            if parent_id:
                url = f"/me/drive/items/{parent_id}:/{kwargs.get('name', 'file')}:/content"
            elif path:
                encoded_path = path.replace("/", "%2F")
                url = f"/me/drive/root:/{encoded_path}:/content"
            else:
                return ConnectorResult.error_result("Must provide path or parent_id")
            
            # Set headers for upload
            headers = {
                "Content-Type": kwargs.get("content_type", "application/octet-stream"),
            }
            
            # Handle overwrite parameter
            if not kwargs.get("overwrite", True):
                headers["If-None-Match"] = "*"
            
            # Upload content
            if isinstance(data, dict):
                # Simple JSON upload
                response = await self._client.put(
                    url,
                    json=data,
                    headers=headers,
                )
            else:
                # Binary upload
                response = await self._client.request(
                    "PUT",
                    url,
                    content=data,
                    headers=headers,
                )
            
            self._parse_rate_limit_headers(dict(response.headers))
            
            if response.status_code in (200, 201):
                return ConnectorResult.success_result(
                    data=response.json(),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            elif response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", 60))
                return ConnectorResult.error_result(
                    "Rate limit exceeded",
                    retry_after=retry_after,
                )
            else:
                return ConnectorResult.error_result(
                    f"Write failed: {response.status_code}"
                )
                
        except Exception as e:
            self._logger.error(f"OneDrive write error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def modify(
        self,
        resource: str,
        resource_id: str,
        data: Dict[str, Any],
        **kwargs
    ) -> ConnectorResult:
        """
        Update file metadata or properties.
        
        Args:
            resource: Resource type
            resource_id: File or folder ID
            data: Properties to update
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with updated metadata
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            url = f"/me/drive/items/{resource_id}"
            
            response = await self._client.patch(
                url,
                json=data,
            )
            
            self._parse_rate_limit_headers(dict(response.headers))
            
            if response.status_code == 200:
                return ConnectorResult.success_result(
                    data=response.json(),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            elif response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", 60))
                return ConnectorResult.error_result(
                    "Rate limit exceeded",
                    retry_after=retry_after,
                )
            else:
                return ConnectorResult.error_result(
                    f"Modify failed: {response.status_code}"
                )
                
        except Exception as e:
            self._logger.error(f"OneDrive modify error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def delete(
        self,
        resource: str,
        resource_id: str,
        **kwargs
    ) -> ConnectorResult:
        """
        Delete file or folder from OneDrive.
        
        Args:
            resource: Resource type
            resource_id: File or folder ID
            **kwargs: Additional options
            
        Returns:
            ConnectorResult indicating success or failure
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            url = f"/me/drive/items/{resource_id}"
            
            response = await self._client.delete(url)
            
            if response.status_code == 204:
                return ConnectorResult.success_result()
            elif response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", 60))
                return ConnectorResult.error_result(
                    "Rate limit exceeded",
                    retry_after=retry_after,
                )
            else:
                return ConnectorResult.error_result(
                    f"Delete failed: {response.status_code}"
                )
                
        except Exception as e:
            self._logger.error(f"OneDrive delete error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def refresh_token(self) -> ConnectorResult:
        """Refresh access token using refresh token."""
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
                return ConnectorResult.error_result(
                    result.error or "Token refresh failed"
                )
                
        except Exception as e:
            self._logger.error(f"OneDrive token refresh error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def list_folder(
        self,
        folder_id: str = "root",
        **kwargs
    ) -> ConnectorResult:
        """
        List contents of a folder.
        
        Args:
            folder_id: Folder ID (default: root)
            **kwargs: Options like 'orderBy', 'filter'
            
        Returns:
            ConnectorResult with folder children
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        try:
            url = f"/me/drive/items/{folder_id}/children"
            
            params = {}
            if kwargs.get("order_by"):
                params["$orderby"] = kwargs["order_by"]
            if kwargs.get("filter"):
                params["$filter"] = kwargs["filter"]
            
            response = await self._client.get(url, params=params)
            
            if response.status_code == 200:
                data = response.json()
                return ConnectorResult.success_result(
                    data=data.get("value", []),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            else:
                return ConnectorResult.error_result(
                    f"List folder failed: {response.status_code}"
                )
                
        except Exception as e:
            self._logger.error(f"OneDrive list folder error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def search(
        self,
        query: str,
        **kwargs
    ) -> ConnectorResult:
        """
        Search for files in OneDrive.
        
        Args:
            query: Search query string
            **kwargs: Options like 'root' folder, 'expand'
            
        Returns:
            ConnectorResult with matching files
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        try:
            url = "/me/drive/root/search(q='" + query + "')"
            
            response = await self._client.get(url)
            
            if response.status_code == 200:
                data = response.json()
                return ConnectorResult.success_result(
                    data=data.get("value", []),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            else:
                return ConnectorResult.error_result(
                    f"Search failed: {response.status_code}"
                )
                
        except Exception as e:
            self._logger.error(f"OneDrive search error: {e}")
            return ConnectorResult.error_result(str(e))