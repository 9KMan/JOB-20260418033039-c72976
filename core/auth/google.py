"""
Google OAuth2 handler.

Implements OAuth2 flow for Google Workspace services including
Drive, Gmail, Calendar, and other Google APIs.
"""

import logging
from typing import Dict, List, Optional
from urllib.parse import urlencode

from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request as GoogleRequest

from core.auth.base import (
    BaseOAuthHandler,
    OAuthResult,
    OAuthToken,
    OAuthError,
)


logger = logging.getLogger(__name__)


class GoogleOAuthHandler(BaseOAuthHandler):
    """
    Google OAuth2 handler.
    
    Supports both user-consent OAuth flow and service account
    authentication for server-to-server communication.
    """
    
    # Google OAuth2 endpoints
    AUTHORIZATION_BASE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URI = "https://oauth2.googleapis.com/token"
    
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str = "",
        scopes: List[str] = None,
        service_account_key_path: Optional[str] = None,
    ):
        """
        Initialize Google OAuth handler.
        
        Args:
            client_id: Google OAuth client ID
            client_secret: Google OAuth client secret
            redirect_uri: OAuth callback URL
            scopes: List of Google API scopes
            service_account_key_path: Path to service account JSON key file
        """
        if scopes is None:
            scopes = [
                "https://www.googleapis.com/auth/userinfo.email",
                "https://www.googleapis.com/auth/drive.readonly",
                "https://www.googleapis.com/auth/gmail.readonly",
            ]
        
        super().__init__(client_id, client_secret, redirect_uri, scopes)
        
        self.service_account_key_path = service_account_key_path
        self._flow: Optional[Flow] = None
        self._logger = logging.getLogger(__name__)
    
    @property
    def provider_name(self) -> str:
        return "google"
    
    def get_authorization_url(self, state: Optional[str] = None) -> str:
        """
        Generate Google authorization URL.
        
        Args:
            state: Optional state parameter for CSRF protection
            
        Returns:
            Full authorization URL for user consent
        """
        # Create OAuth2 session using google_auth_oauthlib
        self._flow = Flow.from_client_config(
            client_config=self._get_client_config(),
            scopes=self.scopes,
            redirect_uri=self.redirect_uri,
        )
        
        # Generate state if not provided
        if state is None:
            import secrets
            state = secrets.token_urlsafe(32)
        
        # Get authorization URL
        auth_url, _ = self._flow.authorization_url(
            access_type="offline",  # Enable refresh token
            prompt="consent",  # Force consent to get refresh token
            state=state,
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
            code: Authorization code from Google callback
            state: State parameter for validation
            
        Returns:
            OAuthResult with token data or error
        """
        try:
            if self._flow is None:
                self._flow = Flow.from_client_config(
                    client_config=self._get_client_config(),
                    scopes=self.scopes,
                    redirect_uri=self.redirect_uri,
                )
            
            self._flow.fetch_token(code=code)
            
            credentials = self._flow.credentials
            
            token = self._parse_credentials(credentials)
            
            return OAuthResult(
                success=True,
                token=token,
                state=state,
            )
            
        except Exception as e:
            self._logger.error(f"Token exchange failed: {e}")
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
            credentials = Credentials(
                token=None,
                refresh_token=refresh_token,
                client_id=self.client_id,
                client_secret=self.client_secret,
                scopes=self.scopes,
            )
            
            # Refresh the credentials
            credentials.refresh(GoogleRequest())
            
            token = self._parse_credentials(credentials)
            
            return OAuthResult(
                success=True,
                token=token,
            )
            
        except Exception as e:
            self._logger.error(f"Token refresh failed: {e}")
            return OAuthResult(
                success=False,
                error=str(e),
            )
    
    async def validate_token(self, token: str) -> bool:
        """
        Validate an access token with Google.
        
        Args:
            token: Access token to validate
            
        Returns:
            True if token is valid, False otherwise
        """
        try:
            credentials = Credentials(token=token)
            credentials.refresh(GoogleRequest())
            return not credentials.expired
        except Exception:
            return False
    
    def _get_client_config(self) -> Dict:
        """
        Get Google OAuth client configuration.
        
        Returns:
            Client config dict for google_auth_oauthlib
        """
        return {
            "web": {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "redirect_uris": [self.redirect_uri],
                "auth_uri": self.AUTHORIZATION_BASE_URL,
                "token_uri": self.TOKEN_URI,
            }
        }
    
    def _get_token_url(self) -> str:
        """Get Google token endpoint URL."""
        return self.TOKEN_URI
    
    def _get_validation_url(self) -> str:
        """Get Google userinfo endpoint for token validation."""
        return "https://www.googleapis.com/oauth2/v2/userinfo"
    
    def _parse_credentials(self, credentials: Credentials) -> OAuthToken:
        """
        Parse google-auth credentials into OAuthToken.
        
        Args:
            credentials: google.oauth2.credentials.Credentials
            
        Returns:
            OAuthToken with parsed data
        """
        import time
        
        expiry = credentials.expiry
        expires_at = expiry.timestamp() if expiry else None
        expires_in = int(expires_at - time.time()) if expires_at else 3600
        
        return OAuthToken(
            access_token=credentials.token,
            token_type="Bearer",
            expires_in=expires_in,
            expires_at=expires_at,
            refresh_token=credentials.refresh_token,
            scope=credentials.scopes or self.scopes,
            id_token=credentials.id_token,
        )
    
    async def get_user_info(self, access_token: str) -> Optional[Dict]:
        """
        Get user profile information from Google.
        
        Args:
            access_token: Valid access token
            
        Returns:
            User profile dict or None on error
        """
        import httpx
        
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    self._get_validation_url(),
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


class GoogleServiceAccountHandler:
    """
    Google service account authentication handler.
    
    Used for server-to-server authentication without user interaction.
    Suitable for background services and webhook processing.
    """
    
    def __init__(
        self,
        service_account_key_path: str,
        scopes: List[str] = None,
    ):
        """
        Initialize service account handler.
        
        Args:
            service_account_key_path: Path to service account JSON key file
            scopes: List of Google API scopes to request
        """
        self.service_account_key_path = service_account_key_path
        self.scopes = scopes or [
            "https://www.googleapis.com/auth/drive.readonly",
            "https://www.googleapis.com/auth/gmail.readonly",
        ]
        self._credentials: Optional[Credentials] = None
        self._logger = logging.getLogger(__name__)
    
    async def get_access_token(self) -> Optional[str]:
        """
        Get an access token using service account credentials.
        
        Returns:
            Access token string or None on failure
        """
        try:
            from google.oauth2 import service_account
            
            credentials = service_account.Credentials.from_service_account_file(
                self.service_account_key_path,
                scopes=self.scopes,
            )
            
            credentials.refresh(GoogleRequest())
            
            return credentials.token
            
        except Exception as e:
            self._logger.error(f"Failed to get service account token: {e}")
            return None
    
    def get_credentials(self) -> Optional[Credentials]:
        """
        Get service account credentials.
        
        Returns:
            google.oauth2.credentials.Credentials or None
        """
        try:
            from google.oauth2 import service_account
            
            if self._credentials is None:
                self._credentials = service_account.Credentials.from_service_account_file(
                    self.service_account_key_path,
                    scopes=self.scopes,
                )
            
            return self._credentials
            
        except Exception as e:
            self._logger.error(f"Failed to load service account credentials: {e}")
            return None