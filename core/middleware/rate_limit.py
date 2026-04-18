"""
Rate limiting middleware.

Implements token bucket rate limiting to protect against
abuse and ensure fair usage across tenants.
"""

import logging
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Callable, Dict, Optional, Tuple

from fastapi import HTTPException, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

logger = logging.getLogger(__name__)


class TokenBucket:
    """
    Token bucket rate limiter implementation.
    
    Uses the token bucket algorithm to control request rates.
    Tokens are added to the bucket at a constant rate up to
    the maximum capacity. Each request consumes a token.
    """
    
    def __init__(
        self,
        rate: float,
        capacity: int,
    ):
        """
        Initialize token bucket.
        
        Args:
            rate: Tokens added per second
            capacity: Maximum tokens in bucket
        """
        self.rate = rate
        self.capacity = capacity
        self.tokens = float(capacity)
        self.last_update = time.time()
    
    def consume(self, tokens: int = 1) -> Tuple[bool, float]:
        """
        Attempt to consume tokens from bucket.
        
        Args:
            tokens: Number of tokens to consume
            
        Returns:
            Tuple of (success, retry_after_seconds)
        """
        # Add tokens based on elapsed time
        now = time.time()
        elapsed = now - self.last_update
        self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
        self.last_update = now
        
        # Try to consume
        if self.tokens >= tokens:
            self.tokens -= tokens
            return True, 0.0
        else:
            # Calculate time until enough tokens are available
            needed = tokens - self.tokens
            retry_after = needed / self.rate
            return False, retry_after
    
    @property
    def available_tokens(self) -> float:
        """Get current number of available tokens."""
        now = time.time()
        elapsed = now - self.last_update
        return min(self.capacity, self.tokens + elapsed * self.rate)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Rate limiting middleware using token bucket algorithm.
    
    Applies per-tenant rate limiting based on configuration.
    Exempts certain paths (health checks) from rate limiting.
    """
    
    # Paths to exempt from rate limiting
    EXEMPT_PATHS: set = {
        "/health",
        "/ready",
        "/live",
        "/metrics",
        "/docs",
        "/redoc",
        "/openapi.json",
    }
    
    def __init__(
        self,
        app: ASGIApp,
        requests_per_minute: int = 60,
        burst_size: int = 10,
        per_tenant: bool = True,
    ):
        """
        Initialize rate limit middleware.
        
        Args:
            app: ASGI application
            requests_per_minute: Steady-state request rate
            burst_size: Maximum burst size (bucket capacity)
            per_tenant: Whether to track per-tenant (vs global)
        """
        super().__init__(app)
        self.requests_per_minute = requests_per_minute
        self.burst_size = burst_size
        self.per_tenant = per_tenant
        
        # Rate = requests per second
        rate = requests_per_minute / 60.0
        
        # Global bucket (used if per_tenant=False)
        self.global_bucket = TokenBucket(rate=rate, capacity=burst_size)
        
        # Per-tenant buckets
        self.tenant_buckets: Dict[str, TokenBucket] = defaultdict(
            lambda: TokenBucket(rate=rate, capacity=burst_size)
        )
        
        # Track rate limit hits for monitoring
        self.hits: Dict[str, int] = defaultdict(int)
        
        self._logger = logging.getLogger(__name__)
    
    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        """
        Apply rate limiting to request.
        
        Args:
            request: Incoming HTTP request
            call_next: Next handler in chain
            
        Returns:
            Response or rate limit error
            
        Raises:
            HTTPException: 429 if rate limit exceeded
        """
        # Skip exempt paths
        if self._is_exempt(request.url.path):
            return await call_next(request)
        
        # Get tenant identifier
        tenant_id = self._get_tenant_id(request)
        
        # Select appropriate bucket
        if self.per_tenant and tenant_id:
            bucket = self.tenant_buckets[tenant_id]
        else:
            bucket = self.global_bucket
        
        # Attempt to consume token
        success, retry_after = bucket.consume()
        
        if not success:
            # Rate limit exceeded
            self.hits[tenant_id or "global"] += 1
            self._logger.warning(
                f"Rate limit exceeded for tenant {tenant_id}: "
                f"retry after {retry_after:.1f}s"
            )
            
            raise HTTPException(
                status_code=429,
                detail={
                    "error": "rate_limit_exceeded",
                    "message": "Too many requests. Please slow down.",
                    "retry_after": int(retry_after) + 1,
                },
                headers={
                    "Retry-After": str(int(retry_after) + 1),
                    "X-RateLimit-Limit": str(self.requests_per_minute),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(int(time.time() + retry_after)),
                }
            )
        
        # Process request
        response = await call_next(request)
        
        # Add rate limit headers
        remaining = int(bucket.available_tokens)
        response.headers["X-RateLimit-Limit"] = str(self.requests_per_minute)
        response.headers["X-RateLimit-Remaining"] = str(max(0, remaining))
        
        return response
    
    def _is_exempt(self, path: str) -> bool:
        """Check if path is exempt from rate limiting."""
        for exempt in self.EXEMPT_PATHS:
            if path.startswith(exempt):
                return True
        return False
    
    def _get_tenant_id(self, request: Request) -> Optional[str]:
        """Extract tenant ID from request."""
        # Try to get from request state (set by auth middleware)
        tenant_id = getattr(request.state, "tenant_id", None)
        
        if not tenant_id:
            # Try from Authorization header (JWT)
            auth_header = request.headers.get("authorization", "")
            if auth_header.startswith("Bearer "):
                try:
                    import base64
                    import json
                    # Simple JWT parsing without verification
                    token = auth_header[7:]
                    payload = token.split(".")[1]
                    # Add padding if needed
                    payload += "=" * (4 - len(payload) % 4)
                    decoded = base64.urlsafe_b64decode(payload)
                    claims = json.loads(decoded)
                    tenant_id = claims.get("tenant_id")
                except Exception:
                    pass
        
        return tenant_id or "anonymous"
    
    def get_stats(self) -> Dict:
        """Get rate limit statistics."""
        return {
            "requests_per_minute": self.requests_per_minute,
            "burst_size": self.burst_size,
            "hits": dict(self.hits),
            "tenants_tracked": len(self.tenant_buckets),
        }


class AdaptiveRateLimiter:
    """
    Adaptive rate limiter that adjusts based on error rates.
    
    Increases rate when error rate is low, decreases when
    errors or timeouts occur frequently.
    """
    
    def __init__(
        self,
        base_rate: int = 60,
        min_rate: int = 10,
        max_rate: int = 600,
        window_seconds: int = 60,
        error_threshold: float = 0.05,
    ):
        """
        Initialize adaptive rate limiter.
        
        Args:
            base_rate: Base requests per minute
            min_rate: Minimum allowed rate
            max_rate: Maximum allowed rate
            window_seconds: Window for error calculation
            error_threshold: Error rate threshold for decrease
        """
        self.base_rate = base_rate
        self.min_rate = min_rate
        self.max_rate = max_rate
        self.window_seconds = window_seconds
        self.error_threshold = error_threshold
        
        self.current_rate = base_rate
        self.request_count = 0
        self.error_count = 0
        self.window_start = time.time()
        
        self._buckets: Dict[str, TokenBucket] = {}
    
    def record_request(self, tenant_id: str, success: bool) -> None:
        """Record a request result for adaptive limiting."""
        self.request_count += 1
        if not success:
            self.error_count += 1
        
        # Check if window has expired
        now = time.time()
        if now - self.window_start >= self.window_seconds:
            self._adjust_rate()
            self._reset_window()
    
    def _adjust_rate(self) -> None:
        """Adjust rate based on error rate."""
        if self.request_count == 0:
            return
        
        error_rate = self.error_count / self.request_count
        
        if error_rate > self.error_threshold:
            # Decrease rate
            self.current_rate = max(self.min_rate, self.current_rate * 0.8)
        elif error_rate < 0.01:
            # Increase rate (aggressive)
            self.current_rate = min(self.max_rate, self.current_rate * 1.1)
    
    def _reset_window(self) -> None:
        """Reset counting window."""
        self.request_count = 0
        self.error_count = 0
        self.window_start = time.time()
    
    def get_bucket(self, tenant_id: str) -> TokenBucket:
        """Get or create token bucket for tenant."""
        if tenant_id not in self._buckets:
            rate = self.current_rate / 60.0
            capacity = max(10, self.current_rate // 6)  # ~10 seconds of burst
            self._buckets[tenant_id] = TokenBucket(rate=rate, capacity=capacity)
        return self._buckets[tenant_id]
    
    def check_limit(self, tenant_id: str) -> Tuple[bool, float]:
        """Check if request is allowed."""
        bucket = self.get_bucket(tenant_id)
        return bucket.consume()