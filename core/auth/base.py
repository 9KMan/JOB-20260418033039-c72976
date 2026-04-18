"""
Base OAuth2 authentication handler.

Provides abstract base class and common functionality for all OAuth providers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from enum import Enum
import logging

import httpx

logger = logging.getLogger(__name__)


class OAuthError(Exception):
    """Base exception for OAuth-related errors."""
    
    def __init__(self, message: str, error_code: Optional[str] = None, status_code: int = 400):
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        super().__init__(self.message)


class TokenRefreshError(OAuthError):
    """Raised when token refresh fails."""
    
    def __init__(self, message: str, error_code: Optional[str] = None):
        super().__init__(message, error_code, status_code=401)


class AuthorizationError(OAuthError):
    """Raised when authorization fails."""
    
    def __init__(self, message: str, error_code: Optional[str] = None):
        super().__init__(message, error_code, status_code=403)


@dataclass
class OAuthToken:
    """OAuth token container with metadata."""
    
    access_token: str
    token_type: str = "Bearer"
    expires_in: int = 3600
    expires_at: Optional[float] = None
    refresh_token: Optional[str] = None
    scope: List[str] = field(default_factory=list)
    id_token: Optional[str] = None
    
    def is_expired(self) -> bool:
        """Check if token is expired or about to expire (1 minute buffer)."""
        if self.expires_at is None:
            return False
        import time
        return time.time() >= (self.expires_at - 60)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for storage."""
        return {
            "access_token": self.access_token,
            "token_type": self.token_type,
            "expires_in": self.expires_in,
            "expires_at": self.expires_at,
            "refresh_token": self.refresh_token,
            "scope": self.scope,
            "id_token": self.id_token,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OAuthToken":
        """Create from dictionary."""
        return cls(
            access_token=data.get("access_token", ""),
            token_type=data.get("token_type", "Bearer"),
            expires_in=data.get("expires_in", 3600),
            expires_at=data.get("expires_at"),
            refresh_token=data.get("refresh_token"),
            scope=data.get("scope", []),
            id_token=data.get("id_token"),
        )


@dataclass
class OAuthResult:
    """Result of an OAuth operation."""
    
    success: bool
    token: Optional[OAuthToken] = None
    error: Optional[str] = None
    error_code: Optional[str] = None
    state: Optional[str] = None


class OAuthProvider(Enum):
    """Supported OAuth providers."""
    
    MICROSOFT = "microsoft"
    GOOGLE = "google"
    SLACK = "slack"
    SALESFORCE = "salesforce"
    HUBSPOT = "hubspot"
    SAP = "sap"


class BaseOAuthHandler(ABC):
    """
    Abstract base class for OAuth2 authentication handlers.
    
    Provides common functionality for OAuth flows including:
    - Authorization URL generation
    - Token exchange
    - Token refresh
    - Token validation
    
    Each provider must implement the abstract methods to handle
    provider-specific behavior.
    """
    
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        scopes: List[str],
        logger: logging.Logger = None,
    ):
        """
        Initialize OAuth handler.
        
        Args:
            client_id: OAuth application client ID
            client_secret: OAuth application client secret
            redirect_uri: Callback URL for authorization code exchange
            scopes: List of OAuth scopes to request
            logger: Optional logger instance
        """
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.scopes = scopes
        self._logger = logger or logging.getLogger(self.__class__.__name__)
    
    @property
    def provider_name(self) -> str:
        """Name of the OAuth provider."""
        return self.__class__.__name__.replace("OAuthHandler", "").lower()
    
    @abstractmethod
    def get_authorization_url(self, state: Optional[str] = None) -> str:
        """
        Generate the authorization URL for user consent.
        
        Args:
            state: Optional state parameter for CSRF protection
            
        Returns:
            Full authorization URL to redirect user to
        """
        pass
    
    @abstractmethod
    async def exchange_code_for_token(
        self,
        code: str,
        state: Optional[str] = None,
    ) -> OAuthResult:
        """
        Exchange authorization code for access token.
        
        Args:
            code: Authorization code from callback
            state: State parameter for validation
            
        Returns:
            OAuthResult with token data or error
        """
        pass
    
    @abstractmethod
    async def refresh_token_handler(
        self,
        refresh_token: str,
    ) -> OAuthResult:
        """
        Refresh an expired access token.
        
        Args:
            refresh_token: The refresh token from previous authentication
            
        Returns:
            OAuthResult with new token data or error
        """
        pass
    
    async def validate_token(self, token: str) -> bool:
        """
        Validate an access token with the OAuth provider.
        
        Args:
            token: Access token to validate
            
        Returns:
            True if token is valid, False otherwise
        """
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    self._get_validation_url(),
                    headers={"Authorization": f"Bearer {token}"}
                )
                return response.status_code == 200
        except Exception as e:
            self._logger.warning(f"Token validation failed: {e}")
            return False
    
    @abstractmethod
    def _get_validation_url(self) -> str:
        """Get the token validation endpoint URL."""
        pass
    
    @abstractmethod
    def _get_token_url(self) -> str:
        """Get the token endpoint URL."""
        pass
    
    def _get_basic_auth_header(self) -> str:
        """Generate Basic auth header for token requests."""
        import base64
        credentials = f"{self.client_id}:{self.client_secret}"
        encoded = base64.b64encode(credentials.encode()).decode()
        return f"Basic {encoded}"
    
    async def _make_token_request(
        self,
        data: Dict[str, str],
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """
        Make a token request to the OAuth provider.
        
        Args:
            data: Form data for token endpoint
            headers: Optional additional headers
            
        Returns:
            JSON response from token endpoint
            
        Raises:
            OAuthError: If request fails
        """
        default_headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }
        if headers:
            default_headers.update(headers)
        
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self._get_token_url(),
                    data=data,
                    headers=default_headers,
                )
                
                if response.status_code >= 400:
                    error_data = response.json() if response.content else {}
                    raise OAuthError(
                        message=error_data.get("error_description", "Token request failed"),
                        error_code=error_data.get("error"),
                        status_code=response.status_code,
                    )
                
                return response.json()
                
        except httpx.RequestError as e:
            self._logger.error(f"Token request failed: {e}")
            raise OAuthError(f"Network error during token request: {str(e)}")
    
    def _parse_token_response(
        self,
        data: Dict[str, Any],
    ) -> OAuthToken:
        """
        Parse token response into OAuthToken object.
        
        Args:
            data: Token endpoint JSON response
            
        Returns:
            OAuthToken with parsed data
        """
        import time
        
        expires_in = data.get("expires_in", 3600)
        expires_at = time.time() + expires_in if expires_in else None
        
        scope_str = data.get("scope", "")
        if isinstance(scope_str, str):
            scope = scope_str.split() if scope_str else self.scopes
        else:
            scope = data.get("scope", self.scopes)
        
        return OAuthToken(
            access_token=data["access_token"],
            token_type=data.get("token_type", "Bearer"),
            expires_in=expires_in,
            expires_at=expires_at,
            refresh_token=data.get("refresh_token"),
            scope=scope,
            id_token=data.get("id_token"),
        )
    
    def parse_token_from_url(self, url: str) -> Dict[str, str]:
        """
        Parse token data from redirect URL query parameters.
        
        Args:
            url: Full redirect URL with query parameters
            
        Returns:
            Dictionary with parsed token data
        """
        from urllib.parse import urlparse, parse_qs
        
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        
        # parse_qs returns lists for values, extract single values
        result = {}
        for key, value in params.items():
            result[key] = value[0] if len(value) == 1 else value
        
        return result