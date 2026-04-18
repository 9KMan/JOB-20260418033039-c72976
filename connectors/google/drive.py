"""
Google Drive connector.

Provides access to Google Drive files and folders via Google Drive API.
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


class GoogleDriveConnector(BaseConnector):
    """
    Google Drive connector.
    
    Provides read, write, modify, and delete operations for
    Google Drive files and folders using the Google Drive API.
    """
    
    API_BASE_URL = "https://www.googleapis.com/drive/v3"
    UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3"
    
    def __init__(
        self,
        tenant_id: str,
        credentials: Dict[str, str],
        config: Dict[str, Any] = None,
    ):
        """
        Initialize Google Drive connector.
        
        Args:
            tenant_id: Tenant identifier
            credentials: OAuth tokens (access_token, refresh_token)
            config: Optional configuration
        """
        super().__init__(tenant_id, credentials, config)
        
        self.access_token = credentials.get("access_token", "")
        self.refresh_token = credentials.get("refresh_token", "")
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
        """Establish connection to Google Drive."""
        try:
            self._client = httpx.AsyncClient(
                base_url=self.API_BASE_URL,
                headers={
                    "Authorization": f"Bearer {self.access_token}",
                    "Content-Type": "application/json",
                },
                timeout=self.config.get("timeout_seconds", 30),
            )
            
            # Verify connection with about.get
            response = await self._client.get("/about", params={"fields": "user"})
            
            if response.status_code == 200:
                self._connected = True
                self._logger.info(f"Connected to Google Drive for tenant {self.tenant_id}")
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
            self._logger.error(f"Google Drive connection error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def disconnect(self) -> ConnectorResult:
        """Close connection to Google Drive."""
        if self._client:
            await self._client.aclose()
            self._client = None
        
        self._connected = False
        return ConnectorResult.success_result()
    
    async def read(
        self,
        resource: str,
        path: str = None,
        file_id: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Read file or folder from Google Drive.
        
        Args:
            resource: 'file' or 'folder'
            path: Path to file (deprecated, use file_id)
            file_id: Google Drive file ID
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with file data or contents
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            if file_id:
                return await self._get_file(file_id, kwargs)
            elif path:
                # Search for file by path
                file_id = await self._find_by_path(path)
                if file_id:
                    return await self._get_file(file_id, kwargs)
                return ConnectorResult.error_result("File not found")
            else:
                return ConnectorResult.error_result("Must provide file_id or path")
                
        except Exception as e:
            self._logger.error(f"Google Drive read error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def _get_file(self, file_id: str, kwargs: Dict) -> ConnectorResult:
        """Get file metadata or content."""
        fields = kwargs.get("fields", "id,name,mimeType,size,modifiedTime,parents")
        
        if kwargs.get("download") and not kwargs.get("export"):
            # Download file content
            url = f"/files/{file_id}"
            params = {"alt": "media"}
            response = await self._client.get(url, params=params)
            
            if response.status_code == 200:
                return ConnectorResult.success_result(
                    data=response.content,
                    rate_limit_remaining=self._rate_limit_remaining,
                )
        elif kwargs.get("export"):
            # Export Google Workspace file
            mime_type = kwargs.get("mime_type", "application/pdf")
            url = f"/files/{file_id}/export"
            params = {"mimeType": mime_type}
            response = await self._client.get(url, params=params)
            
            if response.status_code == 200:
                return ConnectorResult.success_result(
                    data=response.content,
                    rate_limit_remaining=self._rate_limit_remaining,
                )
        else:
            # Get metadata
            url = f"/files/{file_id}"
            params = {"fields": fields}
            response = await self._client.get(url, params=params)
            
            if response.status_code == 200:
                return ConnectorResult.success_result(
                    data=response.json(),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
        
        return self._handle_error_response(response)
    
    async def _find_by_path(self, path: str) -> Optional[str]:
        """Find file ID by path."""
        # Note: Google Drive doesn't support true path-based access
        # This is a simplified implementation
        parts = path.strip("/").split("/")
        
        if len(parts) < 2:
            return None
        
        # Start from root
        query = f"name='{parts[0]}' and mimeType='application/vnd.google-apps.folder'"
        response = await self._client.get(
            "/files",
            params={"q": query, "fields": "files(id,name)"}
        )
        
        if response.status_code != 200:
            return None
        
        files = response.json().get("files", [])
        if not files:
            return None
        
        # Navigate through path
        current_parent = files[0]["id"]
        
        for part in parts[1:]:
            query = f"name='{part}' and '{current_parent}' in parents"
            response = await self._client.get(
                "/files",
                params={"q": query, "fields": "files(id,name,mimeType)"}
            )
            
            if response.status_code != 200:
                return None
            
            files = response.json().get("files", [])
            if not files:
                return None
            
            file_info = files[0]
            if file_info["mimeType"] == "application/vnd.google-apps.folder":
                current_parent = file_info["id"]
            else:
                return file_info["id"]
        
        return current_parent
    
    async def write(
        self,
        resource: str,
        data: Any,
        path: str = None,
        parent_id: str = None,
        name: str = None,
        **kwargs
    ) -> ConnectorResult:
        """
        Upload file to Google Drive.
        
        Args:
            resource: 'file'
            data: File content
            path: Destination path
            parent_id: Parent folder ID
            name: File name (extracted from path if not provided)
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with created file metadata
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            # Determine destination
            if not parent_id and path:
                # Extract parent folder from path
                parts = path.strip("/").rsplit("/", 1)
                if len(parts) == 2:
                    parent_path, name = parts
                    folder_id = await self._find_by_path(parent_path)
                    if folder_id:
                        parent_id = folder_id
            
            if not name:
                name = kwargs.get("name", "Untitled")
            
            # Multipart upload for small files
            mime_type = kwargs.get("mime_type", "application/octet-stream")
            
            metadata = {
                "name": name,
                "parents": [parent_id] if parent_id else ["root"],
            }
            
            # Use multipart upload endpoint
            url = f"{self.UPLOAD_URL}/files"
            params = {"uploadType": "multipart"}
            
            # Build multipart body
            import json
            metadata_json = json.dumps(metadata)
            
            if isinstance(data, str):
                data = data.encode("utf-8")
            elif isinstance(data, dict):
                data = json.dumps(data).encode("utf-8")
                mime_type = "application/json"
            
            response = await self._client.post(
                url,
                params=params,
                content=b"",
                data={"metadata": (None, metadata_json, "application/json")},
                files={"file": (name, data, mime_type)},
            )
            
            if response.status_code == 200:
                return ConnectorResult.success_result(
                    data=response.json(),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Google Drive write error: {e}")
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
            resource_id: File ID
            data: Properties to update
            **kwargs: Additional options
            
        Returns:
            ConnectorResult with updated metadata
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            url = f"/files/{resource_id}"
            
            # Only allow updating certain fields
            allowed_fields = ["name", "description", "parents"]
            update_data = {k: v for k, v in data.items() if k in allowed_fields}
            
            response = await self._client.patch(
                url,
                json=update_data,
                params={"fields": "id,name,mimeType,modifiedTime"},
            )
            
            if response.status_code == 200:
                return ConnectorResult.success_result(
                    data=response.json(),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Google Drive modify error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def delete(
        self,
        resource: str,
        resource_id: str,
        **kwargs
    ) -> ConnectorResult:
        """
        Delete file or folder from Google Drive.
        
        Args:
            resource: Resource type
            resource_id: File ID
            **kwargs: Additional options
            
        Returns:
            ConnectorResult indicating success or failure
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        self._update_activity()
        
        try:
            url = f"/files/{resource_id}"
            
            response = await self._client.delete(url)
            
            if response.status_code == 204:
                return ConnectorResult.success_result()
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Google Drive delete error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def refresh_token(self) -> ConnectorResult:
        """Refresh access token."""
        try:
            from core.auth.google import GoogleOAuthHandler
            from app.config import get_settings
            
            settings = get_settings()
            handler = GoogleOAuthHandler(
                client_id=settings.google.google_client_id,
                client_secret=settings.google.google_client_secret,
                redirect_uri=settings.google.google_redirect_uri,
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
            self._logger.error(f"Google Drive token refresh error: {e}")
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
            **kwargs: Options like 'orderBy', 'fields'
            
        Returns:
            ConnectorResult with folder children
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        try:
            query = f"'{folder_id}' in parents and trashed = false"
            
            params = {"q": query}
            
            if kwargs.get("fields"):
                params["fields"] = kwargs["fields"]
            else:
                params["fields"] = "files(id,name,mimeType,size,modifiedTime)"
            
            if kwargs.get("order_by"):
                params["orderBy"] = kwargs["order_by"]
            
            response = await self._client.get("/files", params=params)
            
            if response.status_code == 200:
                data = response.json()
                return ConnectorResult.success_result(
                    data=data.get("files", []),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Google Drive list folder error: {e}")
            return ConnectorResult.error_result(str(e))
    
    async def search(
        self,
        query: str,
        **kwargs
    ) -> ConnectorResult:
        """
        Search for files in Google Drive.
        
        Args:
            query: Search query string
            **kwargs: Options like 'folder', 'type'
            
        Returns:
            ConnectorResult with matching files
        """
        if not self._connected:
            return ConnectorResult.error_result("Not connected")
        
        try:
            # Build search query
            search_query = f"name contains '{query}' and trashed = false"
            
            if kwargs.get("folder"):
                folder_id = await self._find_by_path(kwargs["folder"])
                if folder_id:
                    search_query += f" and '{folder_id}' in parents"
            
            if kwargs.get("type"):
                if kwargs["type"] == "folder":
                    search_query += " and mimeType = 'application/vnd.google-apps.folder'"
                elif kwargs["type"] == "document":
                    search_query += " and mimeType contains 'google-apps'"
            
            params = {
                "q": search_query,
                "fields": "files(id,name,mimeType,size,modifiedTime)",
            }
            
            if kwargs.get("order_by"):
                params["orderBy"] = kwargs["order_by"]
            
            response = await self._client.get("/files", params=params)
            
            if response.status_code == 200:
                data = response.json()
                return ConnectorResult.success_result(
                    data=data.get("files", []),
                    rate_limit_remaining=self._rate_limit_remaining,
                )
            
            return self._handle_error_response(response)
            
        except Exception as e:
            self._logger.error(f"Google Drive search error: {e}")
            return ConnectorResult.error_result(str(e))
    
    def _handle_error_response(self, response: httpx.Response) -> ConnectorResult:
        """Handle error response."""
        if "X-RateLimit-Remaining" in response.headers:
            try:
                self._rate_limit_remaining = int(response.headers["X-RateLimit-Remaining"])
            except (ValueError, TypeError):
                pass
        
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            return ConnectorResult.error_result(
                "Rate limit exceeded",
                retry_after=int(retry_after) if retry_after else 60,
            )
        
        try:
            error_data = response.json()
            error_message = error_data.get("error", {}).get("message", "Unknown error")
        except Exception:
            error_message = f"Request failed: {response.status_code}"
        
        return ConnectorResult.error_result(error_message)