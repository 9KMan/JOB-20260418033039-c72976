"""
Microsoft Azure AD / Microsoft Graph OAuth2 handler.

Implements OAuth2 flow for Microsoft services including Azure AD,
Microsoft 365, and Microsoft Graph API.
"""

import logging
from typing import Dict, List, Optional
from urllib.parse import urlencode

from msal import ConfidentialClientApplication
from msal.oauth2cli.oidc import OIDC_Prompt

from core.auth.base import (
    BaseOAuthHandler,
    OAuthResult,
    OAuthToken,
    OAuthError,
    OAuthProvider,
)


logger = logging.getLogger(__name__)


class MicrosoftOAuthHandler(BaseOAuthHandler):
    """
    Microsoft Azure AD / Graph OAuth2 handler.
    
    Supports both delegated permissions (user context) and
    application permissions (service principal context).
    Uses MSAL library for token acquisition and cache management.
    """
    
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        tenant_id: str = "common",
        redirect_uri: str = "",
        scopes: List[str] = None,
        authority: str = None,
    ):
        """
        Initialize Microsoft OAuth handler.
        
        Args:
            client_id: Azure AD application client ID
            client_secret: Azure AD application client secret
            tenant_id: Azure AD tenant ID (common, organizations, or specific GUID)
            redirect_uri: OAuth callback URL
            scopes: List of Microsoft Graph scopes
            authority: Optional custom authority URL
        """
        if scopes is None:
            scopes = [
                "User.Read",
                "Files.Read.All",
                "Mail.Read",
                "Sites.Read.All",
                "offline_access",
            ]
        
        super().__init__(client_id, client_secret, redirect_uri, scopes)
        
        self.tenant_id = tenant_id
        
        # Build authority URL
        if authority is None:
            authority = f"https://login.microsoftonline.com/{tenant_id}"
        
        self.authority = authority
        
        # Initialize MSAL confidential client
        self._app = ConfidentialClientApplication(
            client_id=client_id,
            client_credential=client_secret,
            authority=authority,
        )
        
        self._logger = logging.getLogger(__name__)
    
    @property
    def provider_name(self) -> str:
        return "microsoft"
    
    def get_authorization_url(self, state: Optional[str] = None) -> str:
        """
        Generate Microsoft authorization URL.
        
        Args:
            state: Optional state parameter for CSRF protection
            
        Returns:
            Full authorization URL for user consent
        """
        # Build scope string for MSAL
        scopes = self.scopes.copy()
        
        # Generate state if not provided
        if state is None:
            import secrets
            state = secrets.token_urlsafe(32)
        
        # Build authorization URL using MSAL
        auth_url = self._app.get_authorization_request_url(
            scopes=scopes,
            redirect_uri=self.redirect_uri,
            state=state,
            prompt=OIDC_Prompt.NONE.value,  # Don't force re-authentication
        )
        
        return auth_url
    
    async def exchange_code_for_token(
        self,
        code: str,
        state: Optional[str] = None,
    ) -> OAuthResult:
        """
        Exchange authorization code for access token.
        
        Args:
            code: Authorization code from Microsoft callback
            state: State parameter for validation
            
        Returns:
            OAuthResult with token data or error
        """
        try:
            # Use MSAL to acquire token by authorization code
            result = self._app.acquire_token_by_authorization_code(
                code=code,
                scopes=self.scopes,
                redirect_uri=self.redirect_uri,
            )
            
            if "access_token" in result:
                token = self._parse_msal_result(result)
                return OAuthResult(
                    success=True,
                    token=token,
                    state=state,
                )
            else:
                error = result.get("error", "unknown_error")
                error_description = result.get("error_description", "Token exchange failed")
                
                self._logger.warning(f"Token exchange failed: {error} - {error_description}")
                
                return OAuthResult(
                    success=False,
                    error=error_description,
                    error_code=error,
                    state=state,
                )
                
        except Exception as e:
            self._logger.error(f"Token exchange exception: {e}")
            return OAuthResult(
                success=False,
                error=str(e),
                state=state,
            )
    
    async def refresh_token_handler(self, refresh_token: str) -> OAuthResult:
        """
        Refresh access token using refresh token.
        
        Args:
            refresh_token: Previously obtained refresh token
            
        Returns:
            OAuthResult with new token data or error
        """
        try:
            result = self._app.acquire_token_by_refresh_token(
                refresh_token=refresh_token,
                scopes=self.scopes,
            )
            
            if "access_token" in result:
                token = self._parse_msal_result(result)
                return OAuthResult(
                    success=True,
                    token=token,
                )
            else:
                error = result.get("error", "unknown_error")
                error_description = result.get("error_description", "Token refresh failed")
                
                self._logger.warning(f"Token refresh failed: {error} - {error_description}")
                
                return OAuthResult(
                    success=False,
                    error=error_description,
                    error_code=error,
                )
                
        except Exception as e:
            self._logger.error(f"Token refresh exception: {e}")
            return OAuthResult(
                success=False,
                error=str(e),
            )
    
    async def acquire_token_for_client(self) -> OAuthResult:
        """
        Acquire token using client credentials (application permissions).
        
        This is for service principal context, not user context.
        Useful for background services and webhook processing.
        
        Returns:
            OAuthResult with token data or error
        """
        try:
            result = self._app.acquire_token_for_client(
                scopes=["https://graph.microsoft.com/.default"]
            )
            
            if "access_token" in result:
                token = self._parse_msal_result(result)
                return OAuthResult(
                    success=True,
                    token=token,
                )
            else:
                error = result.get("error", "unknown_error")
                error_description = result.get("error_description", "Client credential flow failed")
                
                return OAuthResult(
                    success=False,
                    error=error_description,
                    error_code=error,
                )
                
        except Exception as e:
            self._logger.error(f"Client credential acquisition failed: {e}")
            return OAuthResult(
                success=False,
                error=str(e),
            )
    
    def _get_token_url(self) -> str:
        """Get Microsoft token endpoint URL."""
        return f"{self.authority}/oauth2/v2.0/token"
    
    def _get_validation_url(self) -> str:
        """Get Microsoft Graph me endpoint for token validation."""
        return "https://graph.microsoft.com/v1.0/me"
    
    def _parse_msal_result(self, result: Dict) -> OAuthToken:
        """
        Parse MSAL token result into OAuthToken.
        
        Args:
            result: MSAL token response
            
        Returns:
            OAuthToken with parsed data
        """
        import time
        
        expires_in = result.get("expires_in", 3600)
        expires_at = time.time() + expires_in if expires_in else None
        
        return OAuthToken(
            access_token=result["access_token"],
            token_type=result.get("token_type", "Bearer"),
            expires_in=expires_in,
            expires_at=expires_at,
            refresh_token=result.get("refresh_token"),
            scope=result.get("scope", "").split() if isinstance(result.get("scope"), str) else result.get("scope", self.scopes),
            id_token=result.get("id_token"),
        )
    
    async def get_user_info(self, access_token: str) -> Optional[Dict]:
        """
        Get user profile information from Microsoft Graph.
        
        Args:
            access_token: Valid access token
            
        Returns:
            User profile dict or None on error
        """
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    "https://graph.microsoft.com/v1.0/me",
                    headers={"Authorization": f"Bearer {access_token}"}
                )
                
                if response.status_code == 200:
                    return response.json()
                else:
                    self._logger.warning(f"Failed to get user info: {response.status_code}")
                    return None
                    
        except Exception as e:
            self._logger.error(f"Error getting user info: {e}")
            return None


# Import httpx for user info request
import httpx