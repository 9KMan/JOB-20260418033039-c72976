"""
API dependency injection functions.

Provides FastAPI dependencies for authentication, authorization,
and common request handling patterns.
"""

import logging
from typing import Annotated, Optional

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt

from app.config import get_settings, Settings
from core.models.tenant import TenantContext, TokenData

logger = logging.getLogger(__name__)

# Security scheme for bearer tokens
bearer_scheme = HTTPBearer(auto_error=False)


async def get_settings_dep() -> Settings:
    """Get settings as a dependency."""
    return get_settings()


async def verify_jwt_token(
    credentials: Annotated[Optional[HTTPAuthorizationCredentials], Depends(bearer_scheme)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> TokenData:
    """
    Verify and decode JWT bearer token.
    
    Extracts the JWT from the Authorization header, validates its
    signature and expiration, and returns the token data.
    
    Args:
        credentials: Bearer token credentials from request
        settings: Application settings
        
    Returns:
        TokenData with tenant and user information
        
    Raises:
        HTTPException: If token is missing, invalid, or expired
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.security.secret_key,
            algorithms=[settings.security.jwt_algorithm],
        )
        
        tenant_id: str = payload.get("tenant_id", "")
        user_id: str = payload.get("sub", "")
        scopes: list = payload.get("scopes", [])
        
        if not tenant_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token: missing tenant_id",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        return TokenData(
            tenant_id=tenant_id,
            user_id=user_id,
            scopes=scopes,
            exp=payload.get("exp"),
            iat=payload.get("iat"),
        )
        
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except JWTError as e:
        logger.warning(f"JWT validation failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_tenant(
    token_data: Annotated[TokenData, Depends(verify_jwt_token)],
) -> TenantContext:
    """
    Get current tenant context from verified token.
    
    Converts token data into a tenant context for use in
    request handlers. This ensures all operations are
    scoped to the correct tenant.
    
    Args:
        token_data: Verified token payload
        
    Returns:
        TenantContext for the current request
    """
    return TenantContext(
        tenant_id=token_data.tenant_id,
        user_id=token_data.user_id,
        scopes=token_data.scopes,
    )


async def get_optional_tenant(
    credentials: Annotated[Optional[HTTPAuthorizationCredentials], Depends(bearer_scheme)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> Optional[TenantContext]:
    """
    Get optional tenant context for public endpoints.
    
    Allows endpoints to optionally authenticate and get tenant context
    but doesn't require authentication. Useful for endpoints that
    behave differently based on authentication status.
    
    Args:
        credentials: Optional bearer token credentials
        settings: Application settings
        
    Returns:
        TenantContext if authenticated, None otherwise
    """
    if not credentials:
        return None
    
    try:
        token_data = await verify_jwt_token(credentials, settings)
        return TenantContext(
            tenant_id=token_data.tenant_id,
            user_id=token_data.user_id,
            scopes=token_data.scopes,
        )
    except HTTPException:
        return None


def require_scope(required_scope: str):
    """
    Create a dependency that requires a specific scope.
    
    Use as a dependency in route handlers to enforce scope-based
    authorization.
    
    Args:
        required_scope: The scope that must be present in the token
        
    Returns:
        Dependency function that validates scope presence
    """
    async def scope_validator(
        token_data: Annotated[TokenData, Depends(verify_jwt_token)],
    ) -> TokenData:
        if required_scope not in token_data.scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Required scope '{required_scope}' not present",
            )
        return token_data
    
    return scope_validator


def require_any_scope(*required_scopes: str):
    """
    Create a dependency that requires any of the specified scopes.
    
    Args:
        *required_scopes: Scopes, any of which grants access
        
    Returns:
        Dependency function that validates presence of any scope
    """
    async def scope_validator(
        token_data: Annotated[TokenData, Depends(verify_jwt_token)],
    ) -> TokenData:
        if not any(scope in token_data.scopes for scope in required_scopes):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Required one of scopes: {required_scopes}",
            )
        return token_data
    
    return scope_validator


async def get_client_ip(
    x_forwarded_for: Optional[str] = Header(None),
    x_real_ip: Optional[str] = Header(None),
    remote_addr: Optional[str] = None,
) -> str:
    """
    Extract client IP address from request headers.
    
    Handles both direct connections and proxied requests
    via X-Forwarded-For or X-Real-IP headers.
    
    Args:
        x_forwarded_for: X-Forwarded-For header value
        x_real_ip: X-Real-IP header value
        remote_addr: Direct connection remote address
        
    Returns:
        Client IP address string
    """
    if x_forwarded_for:
        # Take the first IP in the chain (original client)
        return x_forwarded_for.split(",")[0].strip()
    if x_real_ip:
        return x_real_ip
    return remote_addr or "unknown"


def create_access_token(
    settings: Settings,
    tenant_id: str,
    user_id: str,
    scopes: list[str] = None,
) -> str:
    """
    Create a new JWT access token.
    
    Utility function for generating access tokens during
    the OAuth flow or for testing.
    
    Args:
        settings: Application settings
        tenant_id: Tenant identifier
        user_id: User identifier
        scopes: List of permission scopes
        
    Returns:
        Encoded JWT token string
    """
    from datetime import datetime, timedelta, timezone
    
    if scopes is None:
        scopes = []
    
    exp = datetime.now(timezone.utc) + timedelta(
        minutes=settings.security.access_token_expire_minutes
    )
    
    payload = {
        "tenant_id": tenant_id,
        "sub": user_id,
        "scopes": scopes,
        "exp": exp,
        "iat": datetime.now(timezone.utc),
    }
    
    return jwt.encode(
        payload,
        settings.security.secret_key,
        algorithm=settings.security.jwt_algorithm,
    )


# Type aliases for common dependencies
AuthenticatedTenant = Annotated[TenantContext, Depends(get_current_tenant)]
OptionalTenant = Annotated[Optional[TenantContext], Depends(get_optional_tenant)]