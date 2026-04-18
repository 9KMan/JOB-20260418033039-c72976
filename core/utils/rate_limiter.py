"""
Rate limiter utility for managing API call limits.

Provides token bucket and sliding window implementations
for client-side rate limit management.
"""

import asyncio
import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class RateLimitInfo:
    """Information about current rate limit status."""
    
    limit: int
    remaining: int
    reset_at: float
    retry_after: Optional[float] = None
    
    @property
    def is_exhausted(self) -> bool:
        """Check if rate limit is exhausted."""
        return self.remaining <= 0
    
    @property
    def seconds_until_reset(self) -> float:
        """Get seconds until rate limit resets."""
        return max(0, self.reset_at - time.time())


class RateLimiter:
    """
    Rate limiter with token bucket and per-resource tracking.
    
    Manages rate limits for multiple resources with automatic
    retry-after handling when limits are hit.
    """
    
    def __init__(
        self,
        default_limit: int = 60,
        default_window: float = 60.0,
    ):
        """
        Initialize rate limiter.
        
        Args:
            default_limit: Default requests per window
            default_window: Default window duration in seconds
        """
        self.default_limit = default_limit
        self.default_window = default_window
        
        # Per-resource buckets
        self._buckets: Dict[str, deque] = defaultdict(
            lambda: deque(maxlen=self.default_limit)
        )
        
        # Per-resource limits (can be overridden)
        self._limits: Dict[str, int] = {}
        
        # Per-resource windows
        self._windows: Dict[str, float] = {}
        
        # Lock for thread-safe operations
        self._lock = asyncio.Lock()
        
        self._logger = logging.getLogger(__name__)
    
    async def acquire(
        self,
        resource: str,
        tokens: int = 1,
        limit: Optional[int] = None,
        window: Optional[float] = None,
    ) -> Tuple[bool, Optional[RateLimitInfo]]:
        """
        Acquire tokens for a resource.
        
        Args:
            resource: Resource identifier
            tokens: Number of tokens to acquire
            limit: Optional override for rate limit
            window: Optional override for window duration
            
        Returns:
            Tuple of (acquired, rate_limit_info)
        """
        async with self._lock:
            now = time.time()
            
            # Get or set limit
            if resource in self._limits:
                effective_limit = self._limits[resource]
            else:
                effective_limit = limit or self.default_limit
            
            # Get or set window
            effective_window = window or self.default_window
            
            # Get bucket for resource
            bucket = self._buckets[resource]
            
            # Clean up old timestamps
            window_start = now - effective_window
            while bucket and bucket[0] < window_start:
                bucket.popleft()
            
            # Check if we can acquire
            if len(bucket) + tokens <= effective_limit:
                # Acquire tokens
                for _ in range(tokens):
                    bucket.append(now)
                
                return True, None
            
            # Rate limited
            reset_at = bucket[0] + effective_window if bucket else now + effective_window
            retry_after = max(0, reset_at - now)
            
            info = RateLimitInfo(
                limit=effective_limit,
                remaining=max(0, effective_limit - len(bucket)),
                reset_at=reset_at,
                retry_after=retry_after,
            )
            
            return False, info
    
    async def wait_and_acquire(
        self,
        resource: str,
        tokens: int = 1,
        limit: Optional[int] = None,
        window: Optional[float] = None,
        timeout: Optional[float] = None,
    ) -> bool:
        """
        Wait until tokens are available and acquire them.
        
        Args:
            resource: Resource identifier
            tokens: Number of tokens to acquire
            limit: Optional override for rate limit
            window: Optional override for window duration
            timeout: Maximum time to wait (None = no limit)
            
        Returns:
            True if acquired, False if timeout
        """
        start_time = time.time()
        
        while True:
            acquired, info = await self.acquire(resource, tokens, limit, window)
            
            if acquired:
                return True
            
            if info and info.retry_after:
                # Wait for retry-after period
                wait_time = min(
                    info.retry_after,
                    timeout - (time.time() - start_time) if timeout else info.retry_after,
                )
                
                if wait_time <= 0:
                    return False
                
                self._logger.debug(
                    f"Rate limit hit for {resource}, waiting {wait_time:.2f}s"
                )
                await asyncio.sleep(min(wait_time, 1.0))  # Sleep in small increments
            else:
                # No specific wait time, use default
                await asyncio.sleep(1.0)
            
            # Check timeout
            if timeout and (time.time() - start_time) >= timeout:
                return False
    
    def set_limit(self, resource: str, limit: int, window: float = None) -> None:
        """
        Set rate limit for a resource.
        
        Args:
            resource: Resource identifier
            limit: Requests per window
            window: Window duration in seconds
        """
        self._limits[resource] = limit
        if window is not None:
            self._windows[resource] = window
    
    def get_status(self, resource: str) -> Optional[RateLimitInfo]:
        """
        Get current rate limit status for resource.
        
        Args:
            resource: Resource identifier
            
        Returns:
            RateLimitInfo or None if no requests made
        """
        if resource not in self._buckets:
            return None
        
        now = time.time()
        window = self._windows.get(resource, self.default_window)
        limit = self._limits.get(resource, self.default_limit)
        
        bucket = self._buckets[resource]
        
        # Clean up old timestamps
        window_start = now - window
        while bucket and bucket[0] < window_start:
            bucket.popleft()
        
        remaining = max(0, limit - len(bucket))
        reset_at = bucket[0] + window if bucket else now + window
        
        return RateLimitInfo(
            limit=limit,
            remaining=remaining,
            reset_at=reset_at,
        )
    
    def reset(self, resource: str) -> None:
        """
        Reset rate limit state for a resource.
        
        Args:
            resource: Resource identifier
        """
        if resource in self._buckets:
            self._buckets[resource].clear()
    
    def reset_all(self) -> None:
        """Reset all rate limit state."""
        self._buckets.clear()
        self._limits.clear()
        self._windows.clear()


class SlidingWindowRateLimiter:
    """
    Sliding window rate limiter for more precise control.
    
    Uses a sliding window algorithm instead of token bucket
    for more accurate rate limiting.
    """
    
    def __init__(
        self,
        limit: int = 60,
        window_seconds: float = 60.0,
    ):
        """
        Initialize sliding window rate limiter.
        
        Args:
            limit: Maximum requests per window
            window_seconds: Window duration in seconds
        """
        self.limit = limit
        self.window_seconds = window_seconds
        
        self._requests: deque = deque()
        self._lock = asyncio.Lock()
    
    async def acquire(self) -> bool:
        """
        Try to acquire permission to make a request.
        
        Returns:
            True if allowed, False if rate limited
        """
        async with self._lock:
            now = time.time()
            window_start = now - self.window_seconds
            
            # Remove requests outside window
            while self._requests and self._requests[0] < window_start:
                self._requests.popleft()
            
            # Check if we can make request
            if len(self._requests) < self.limit:
                self._requests.append(now)
                return True
            
            return False
    
    async def wait_for_slot(self, timeout: float = None) -> bool:
        """
        Wait until a request slot is available.
        
        Args:
            timeout: Maximum time to wait
            
        Returns:
            True if slot acquired, False if timeout
        """
        start_time = time.time()
        
        while True:
            if await self.acquire():
                return True
            
            if timeout and (time.time() - start_time) >= timeout:
                return False
            
            await asyncio.sleep(0.1)
    
    def get_status(self) -> RateLimitInfo:
        """Get current rate limit status."""
        now = time.time()
        window_start = now - self.window_seconds
        
        while self._requests and self._requests[0] < window_start:
            self._requests.popleft()
        
        remaining = max(0, self.limit - len(self._requests))
        reset_at = self._requests[0] + self.window_seconds if self._requests else now + self.window_seconds
        
        return RateLimitInfo(
            limit=self.limit,
            remaining=remaining,
            reset_at=reset_at,
        )
    
    def reset(self) -> None:
        """Reset rate limiter state."""
        self._requests.clear()


class MultiTierRateLimiter:
    """
    Rate limiter with multiple tiers (e.g., per-second, per-minute, per-day).
    
    Useful for APIs with different limits at different time scales.
    """
    
    def __init__(self):
        """Initialize multi-tier rate limiter."""
        self.tiers: Dict[str, SlidingWindowRateLimiter] = {}
        self._lock = asyncio.Lock()
    
    def add_tier(self, name: str, limit: int, window_seconds: float) -> None:
        """
        Add a rate limit tier.
        
        Args:
            name: Tier name
            limit: Maximum requests in window
            window_seconds: Window duration
        """
        self.tiers[name] = SlidingWindowRateLimiter(limit, window_seconds)
    
    async def acquire(self, *tier_names: str) -> bool:
        """
        Acquire from multiple tiers.
        
        Args:
            *tier_names: Names of tiers to check
            
        Returns:
            True if all tiers allow the request
        """
        async with self._lock:
            for name in tier_names:
                if name not in self.tiers:
                    continue
                
                limiter = self.tiers[name]
                now = time.time()
                window_start = now - limiter.window_seconds
                
                # Clean old requests
                while limiter._requests and limiter._requests[0] < window_start:
                    limiter._requests.popleft()
                
                # Check tier limit
                if len(limiter._requests) >= limiter.limit:
                    return False
            
            # All tiers allow - record request
            for name in tier_names:
                if name in self.tiers:
                    self.tiers[name]._requests.append(time.time())
            
            return True
    
    async def wait_for_all(self, *tier_names: str, timeout: float = None) -> bool:
        """
        Wait for all tiers to allow request.
        
        Args:
            *tier_names: Names of tiers
            timeout: Maximum wait time
            
        Returns:
            True if acquired, False if timeout
        """
        start_time = time.time()
        
        while True:
            if await self.acquire(*tier_names):
                return True
            
            if timeout and (time.time() - start_time) >= timeout:
                return False
            
            await asyncio.sleep(0.1)


# Global rate limiter instance
_global_limiter: Optional[RateLimiter] = None


def get_rate_limiter() -> RateLimiter:
    """Get global rate limiter instance."""
    global _global_limiter
    if _global_limiter is None:
        _global_limiter = RateLimiter()
    return _global_limiter