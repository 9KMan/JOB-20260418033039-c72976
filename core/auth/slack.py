"""
Slack OAuth2 handler.

Implements OAuth2 flow for Slack workspace apps with token rotation support.
"""

import logging
from typing import Dict, List, Optional

from slack_sdk import WebClient
from slack_sdk.oauth import OAuthUtilities
from slack_sdk.errors import SlackApiError

from core.auth.base import (
    BaseOAuthHandler,
    OAuthResult,
    OAuthToken,
    OAuthError,
)


logger = logging.getLogger(__name__)


class SlackOAuthHandler(BaseOAuthHandler):
    """
    Slack OAuth2 handler.
    
    Supports user authentication flows and provides methods for
    token management including rotation and revocation.
    """
    
    # Slack OAuth2 endpoints
    AUTHORIZATION_URL = "https://slack.com/oauth/v2/authorize"
    TOKEN_URL = "https://slack.com/api/oauth.v2.access"
    
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str = "",
        scopes: List[str] = None,
        signing_secret: str = "",
    ):
        """
        Initialize Slack OAuth handler.
        
        Args:
            client_id: Slack app client ID
            client_secret: Slack app client secret
            redirect_uri: OAuth callback URL
            scopes: List of Slack OAuth scopes
            signing_secret: Slack signing secret for webhook verification
        """
        if scopes is None:
            scopes = [
                "channels:read",
                "chat:write",
                "files:read",
                "files:write",
                "users:read",
            ]
        
        super().__init__(client_id, client_secret, redirect_uri, scopes)
        
        self.signing_secret = signing_secret
        self._logger = logging.getLogger(__name__)
    
    @property
    def provider_name(self) -> str:
        return "slack"
    
    def get_authorization_url(self, state: Optional[str] = None) -> str:
        """
        Generate Slack authorization URL.
        
        Args:
            state: Optional state parameter for CSRF protection
            
        Returns:
            Full authorization URL for user consent
        """
        # Build scopes string
        scopes_str = ",".join(self.scopes)
        
        # Generate state if not provided
        if state is None:
            import secrets
            state = secrets.token_urlsafe(32)
        
        # Build authorization URL
        params = {
            "client_id": self.client_id,
            "scope": scopes_str,
            "redirect_uri": self.redirect_uri,
            "state": state,
        }
        
        from urllib.parse import urlencode
        return f"{self.AUTHORIZATION_URL}?{urlencode(params)}"
    
    async def exchange_code_for_token(
        self,
        code: str,
        state: Optional[str] = None,
    ) -> OAuthResult:
        """
        Exchange authorization code for access token.
        
        Args:
            code: Authorization code from Slack callback
            state: State parameter for validation
            
        Returns:
            OAuthResult with token data or error
        """
        try:
            import httpx
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self.TOKEN_URL,
                    data={
                        "client_id": self.client_id,
                        "client_secret": self.client_secret,
                        "code": code,
                        "redirect_uri": self.redirect_uri,
                    },
                )
                
                data = response.json()
                
                if data.get("ok"):
                    token = self._parse_slack_response(data)
                    return OAuthResult(
                        success=True,
                        token=token,
                        state=state,
                    )
                else:
                    error = data.get("error", "unknown_error")
                    return OAuthResult(
                        success=False,
                        error=error,
                        error_code=error,
                        state=state,
                    )
                    
        except Exception as e:
            self._logger.error(f"Slack token exchange failed: {e}")
            return OAuthResult(
                success=False,
                error=str(e),
                state=state,
            )
    
    async def refresh_token_handler(self, refresh_token: str) -> OAuthResult:
        """
        Refresh Slack access token.
        
        Note: Slack doesn't support traditional refresh tokens.
        This method attempts to use the existing token or indicates
        that re-authorization is needed.
        
        Args:
            refresh_token: The access token to refresh
            
        Returns:
            OAuthResult with current token (no refresh for Slack)
        """
        # Slack uses token rotation - check if token is still valid
        try:
            client = WebClient(token=refresh_token)
            auth_test = client.auth_test()
            
            if auth_test["ok"]:
                # Token is still valid, return it
                return OAuthResult(
                    success=True,
                    token=OAuthToken(
                        access_token=refresh_token,
                        token_type="Bearer",
                        expires_in=None,  # Slack tokens don't expire unless rotated
                        refresh_token=None,
                        scope=auth_test.get("scopes", []),
                    ),
                )
            else:
                return OAuthResult(
                    success=False,
                    error="Token validation failed",
                    error_code="invalid_token",
                )
                
        except SlackApiError as e:
            self._logger.warning(f"Token refresh failed: {e}")
            return OAuthResult(
                success=False,
                error=str(e),
                error_code=e.response.get("error", "unknown"),
            )
    
    async def revoke_token(self, token: str) -> bool:
        """
        Revoke a Slack access token.
        
        Args:
            token: Access token to revoke
            
        Returns:
            True if revoked successfully, False otherwise
        """
        try:
            import httpx
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    "https://slack.com/api/auth.revoke",
                    data={"token": token},
                )
                
                data = response.json()
                return data.get("ok", False)
                
        except Exception as e:
            self._logger.error(f"Token revocation failed: {e}")
            return False
    
    async def validate_token(self, token: str) -> bool:
        """
        Validate a Slack access token.
        
        Args:
            token: Access token to validate
            
        Returns:
            True if token is valid, False otherwise
        """
        try:
            client = WebClient(token=token)
            auth_test = client.auth_test()
            return auth_test.get("ok", False)
        except Exception:
            return False
    
    def _get_token_url(self) -> str:
        """Get Slack token endpoint URL."""
        return self.TOKEN_URL
    
    def _get_validation_url(self) -> str:
        """Get Slack auth.test endpoint for token validation."""
        return "https://slack.com/api/auth.test"
    
    def _parse_slack_response(self, data: Dict) -> OAuthToken:
        """
        Parse Slack OAuth response into OAuthToken.
        
        Args:
            data: Slack OAuth API response
            
        Returns:
            OAuthToken with parsed data
        """
        # Handle both classic and granular token formats
        if "authed_user" in data:
            # Granular token format (newer)
            authed_user = data["authed_user"]
            return OAuthToken(
                access_token=authed_user.get("access_token", ""),
                token_type="Bearer",
                expires_in=authed_user.get("expires_in"),
                expires_at=None,
                refresh_token=authed_user.get("refresh_token"),
                scope=authed_user.get("scope", "").split(",") if authed_user.get("scope") else self.scopes,
            )
        elif "access_token" in data:
            # Classic token format
            return OAuthToken(
                access_token=data["access_token"],
                token_type="Bearer",
                expires_in=data.get("expires_in"),
                expires_at=None,
                refresh_token=data.get("refresh_token"),
                scope=data.get("scope", "").split(",") if isinstance(data.get("scope"), str) else data.get("scope", self.scopes),
            )
        else:
            raise OAuthError("Invalid Slack OAuth response - no access token")
    
    def get_workspace_info(self, token: str) -> Optional[Dict]:
        """
        Get workspace information from Slack.
        
        Args:
            token: Access token
            
        Returns:
            Workspace info dict or None on error
        """
        try:
            client = WebClient(token=token)
            team_info = client.team_info()
            
            if team_info.get("ok"):
                return team_info["team"]
            return None
        except SlackApiError as e:
            self._logger.warning(f"Failed to get workspace info: {e}")
            return None
    
    async def get_user_info(self, token: str, user_id: str) -> Optional[Dict]:
        """
        Get user profile information from Slack.
        
        Args:
            token: Access token
            user_id: Slack user ID
            
        Returns:
            User profile dict or None on error
        """
        try:
            client = WebClient(token=token)
            user_info = client.users_info(user=user_id)
            
            if user_info.get("ok"):
                return user_info["user"]
            return None
        except SlackApiError as e:
            self._logger.warning(f"Failed to get user info: {e}")
            return None


class SlackWebhookVerifier:
    """
    Slack webhook signature verifier.
    
    Validates that incoming webhooks are actually from Slack
    by verifying the HMAC-SHA256 signature.
    """
    
    def __init__(self, signing_secret: str):
        """
        Initialize webhook verifier.
        
        Args:
            signing_secret: Slack signing secret from app settings
        """
        self.signing_secret = signing_secret
        self._logger = logging.getLogger(__name__)
    
    def verify(
        self,
        timestamp: str,
        body: str,
        signature: str,
    ) -> bool:
        """
        Verify Slack webhook signature.
        
        Args:
            timestamp: X-Slack-Request-Timestamp header value
            body: Raw request body as string
            signature: X-Slack-Signature header value
            
        Returns:
            True if signature is valid, False otherwise
        """
        import hashlib
        import hmac
        import time
        
        # Check timestamp to prevent replay attacks
        try:
            ts = int(timestamp)
            current_time = int(time.time())
            if abs(current_time - ts) > 300:  # 5 minute window
                self._logger.warning("Slack webhook timestamp too old")
                return False
        except ValueError:
            return False
        
        # Create expected signature
        base_string = f"v0:{timestamp}:{body}"
        expected = "v0=" + hmac.new(
            self.signing_secret.encode(),
            base_string.encode(),
            hashlib.sha256
        ).hexdigest()
        
        # Constant-time comparison
        return hmac.compare_digest(expected, signature)