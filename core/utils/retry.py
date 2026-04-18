"""
Retry utilities with exponential backoff and circuit breaker.

Provides configurable retry logic with:
- Exponential backoff with jitter
- Rate limit (429) handling
- Server error (5xx) retry with circuit breaker
- Maximum retry limits
"""

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field
from functools import wraps
from typing import Any, Callable, Optional, Type, TypeVar, Union

logger = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass
class RetryConfig:
    """
    Configuration for retry behavior.
    
    Attributes:
        max_retries: Maximum number of retry attempts
        base_delay: Initial delay between retries in seconds
        max_delay: Maximum delay between retries
        exponential_base: Base for exponential calculation
        jitter: Whether to add random jitter to delays
        retry_on_status: HTTP status codes that trigger retry
        retry_on_exceptions: Exception types that trigger retry
    """
    
    max_retries: int = 5
    base_delay: float = 1.0
    max_delay: float = 60.0
    exponential_base: float = 2.0
    jitter: bool = True
    retry_on_status: tuple[int, ...] = (429, 500, 502, 503, 504)
    retry_on_exceptions: tuple[type, ...] = (
        ConnectionError,
        TimeoutError,
        asyncio.TimeoutError,
    )


@dataclass
class RetryState:
    """Tracks state during retry attempts."""
    
    attempt: int = 0
    last_delay: float = 0.0
    total_delay: float = 0.0
    last_error: Optional[Exception] = None
    errors: list = field(default_factory=list)


class CircuitBreakerOpen(Exception):
    """Raised when circuit breaker is open and request is blocked."""
    
    def __init__(self, message: str = "Circuit breaker is open"):
        self.message = message
        super().__init__(self.message)


class CircuitBreaker:
    """
    Circuit breaker implementation for failing fast on repeated errors.
    
    States:
    - CLOSED: Normal operation, requests pass through
    - OPEN: Too many failures, requests are blocked
    - HALF_OPEN: Testing if service recovered
    """
    
    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 30.0,
        half_open_max_calls: int = 3,
    ):
        """
        Initialize circuit breaker.
        
        Args:
            failure_threshold: Number of failures before opening
            recovery_timeout: Seconds to wait before trying again
            half_open_max_calls: Max calls in half-open state
        """
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_max_calls = half_open_max_calls
        
        self.state = "closed"  # closed, open, half_open
        self.failure_count = 0
        self.last_failure_time: Optional[float] = None
        self.half_open_calls = 0
    
    def record_success(self) -> None:
        """Record a successful call."""
        self.failure_count = 0
        if self.state == "half_open":
            self.half_open_calls += 1
            if self.half_open_calls >= self.half_open_max_calls:
                self.state = "closed"
                self.half_open_calls = 0
    
    def record_failure(self) -> None:
        """Record a failed call."""
        self.failure_count += 1
        self.last_failure_time = time.time()
        
        if self.state == "half_open":
            self.state = "open"
        elif self.failure_count >= self.failure_threshold:
            self.state = "open"
    
    def can_execute(self) -> bool:
        """Check if request can proceed."""
        if self.state == "closed":
            return True
        
        if self.state == "open":
            # Check if recovery timeout has passed
            if self.last_failure_time and \
               time.time() - self.last_failure_time >= self.recovery_timeout:
                self.state = "half_open"
                self.half_open_calls = 0
                return True
            return False
        
        if self.state == "half_open":
            return self.half_open_calls < self.half_open_max_calls
        
        return False
    
    @property
    def status(self) -> str:
        """Get current circuit state."""
        return self.state


async def exponential_backoff(
    attempt: int,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    exponential_base: float = 2.0,
    jitter: bool = True,
) -> float:
    """
    Calculate delay for retry attempt with exponential backoff.
    
    Args:
        attempt: Current retry attempt number (0-indexed)
        base_delay: Initial delay in seconds
        max_delay: Maximum delay cap
        exponential_base: Multiplier for each attempt
        jitter: Whether to add random jitter
        
    Returns:
        Delay in seconds before next retry
    """
    if attempt <= 0:
        return 0.0
    
    # Calculate exponential delay
    delay = base_delay * (exponential_base ** (attempt - 1))
    
    # Cap at maximum
    delay = min(delay, max_delay)
    
    # Add jitter to prevent thundering herd
    if jitter:
        jitter_amount = delay * random.uniform(0, 0.3)  # Up to 30% jitter
        delay += jitter_amount
    
    return delay


async def retry_with_backoff(
    coro: Callable,
    config: RetryConfig = None,
    on_retry: Optional[Callable] = None,
) -> Any:
    """
    Retry an async operation with exponential backoff.
    
    Args:
        coro: Coroutine to execute
        config: Retry configuration
        on_retry: Optional callback called on each retry
        
    Returns:
        Result of the coroutine
        
    Raises:
        Last exception if all retries exhausted
    """
    if config is None:
        config = RetryConfig()
    
    state = RetryState()
    
    while state.attempt <= config.max_retries:
        try:
            result = await coro()
            
            # Success - record if this was a retry
            if state.attempt > 0:
                logger.info(f"Retry succeeded after {state.attempt} attempts")
            
            return result
            
        except Exception as e:
            state.last_error = e
            state.errors.append(e)
            
            # Check if we should retry
            should_retry = _should_retry(e, config)
            
            if not should_retry or state.attempt >= config.max_retries:
                logger.error(
                    f"Retry exhausted after {state.attempt} attempts: {e}"
                )
                raise
            
            # Calculate delay
            state.attempt += 1
            state.last_delay = await exponential_backoff(
                state.attempt,
                config.base_delay,
                config.max_delay,
                config.exponential_base,
                config.jitter,
            )
            state.total_delay += state.last_delay
            
            logger.warning(
                f"Retry {state.attempt}/{config.max_retries} after "
                f"{state.last_delay:.2f}s: {e}"
            )
            
            # Call on_retry callback if provided
            if on_retry:
                await on_retry(state, e)
            
            # Wait before retry
            await asyncio.sleep(state.last_delay)
    
    # Should not reach here, but just in case
    raise state.last_error


def _should_retry(exception: Exception, config: RetryConfig) -> bool:
    """Determine if exception should trigger a retry."""
    # Check exception type
    for exc_type in config.retry_on_exceptions:
        if isinstance(exception, exc_type):
            return True
    
    # Check if it's an HTTP-like response with status code
    if hasattr(exception, "status_code"):
        status = getattr(exception, "status_code")
        if status in config.retry_on_status:
            return True
    
    # Check for rate limit indicator
    if "429" in str(exception) or "rate limit" in str(exception).lower():
        return True
    
    return False


def with_retry(config: RetryConfig = None):
    """
    Decorator to add retry logic to async functions.
    
    Args:
        config: Retry configuration
        
    Usage:
        @with_retry(RetryConfig(max_retries=3))
        async def my_function():
            ...
    """
    if config is None:
        config = RetryConfig()
    
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args, **kwargs):
            async def call():
                return await func(*args, **kwargs)
            
            return await retry_with_backoff(call, config)
        
        return wrapper
    
    return decorator


class RateLimitRetry:
    """
    Special retry handler for rate limit (429) responses.
    
    Extracts Retry-After header and respects it.
    """
    
    @staticmethod
    async def handle_429(
        response_headers: dict,
        config: RetryConfig = None,
    ) -> float:
        """
        Calculate delay for 429 response.
        
        Args:
            response_headers: HTTP response headers
            config: Retry configuration
            
        Returns:
            Delay in seconds to wait
        """
        if config is None:
            config = RetryConfig()
        
        # Check for Retry-After header
        retry_after = response_headers.get("Retry-After")
        if retry_after:
            try:
                return float(retry_after)
            except ValueError:
                pass
        
        # Also check for X-RateLimit-Reset
        rate_reset = response_headers.get("X-RateLimit-Reset")
        if rate_reset:
            try:
                reset_time = int(rate_reset)
                current_time = int(time.time())
                if reset_time > current_time:
                    return float(reset_time - current_time)
            except ValueError:
                pass
        
        # Fall back to exponential backoff
        return await exponential_backoff(
            1,  # First retry
            config.base_delay,
            config.max_delay,
            config.exponential_base,
            config.jitter,
        )


async def retry_http_request(
    method: str,
    url: str,
    client,
    config: RetryConfig = None,
    **kwargs
) -> Any:
    """
    Retry an HTTP request with proper backoff.
    
    Args:
        method: HTTP method
        url: Request URL
        client: httpx AsyncClient instance
        config: Retry configuration
        **kwargs: Additional arguments to pass to client.request
        
    Returns:
        HTTP response
        
    Raises:
        Last exception if all retries exhausted
    """
    if config is None:
        config = RetryConfig()
    
    state = RetryState()
    
    while state.attempt <= config.max_retries:
        try:
            response = await client.request(method, url, **kwargs)
            
            # Success
            if response.status_code < 400:
                return response
            
            # Check if should retry
            if response.status_code in config.retry_on_status:
                # Rate limit handling
                if response.status_code == 429:
                    delay = await RateLimitRetry.handle_429(
                        dict(response.headers),
                        config,
                    )
                else:
                    state.attempt += 1
                    delay = await exponential_backoff(
                        state.attempt,
                        config.base_delay,
                        config.max_delay,
                        config.exponential_base,
                        config.jitter,
                    )
                
                if state.attempt <= config.max_retries:
                    logger.warning(
                        f"HTTP {response.status_code} retry {state.attempt}/"
                        f"{config.max_retries} after {delay:.2f}s"
                    )
                    await asyncio.sleep(delay)
                    continue
            
            # Non-retryable error
            return response
            
        except Exception as e:
            state.last_error = e
            state.errors.append(e)
            
            # Check if should retry
            should_retry = _should_retry(e, config)
            
            if not should_retry or state.attempt >= config.max_retries:
                raise
            
            # Calculate delay
            state.attempt += 1
            state.last_delay = await exponential_backoff(
                state.attempt,
                config.base_delay,
                config.max_delay,
                config.exponential_base,
                config.jitter,
            )
            
            logger.warning(f"Request retry {state.attempt}: {e}")
            await asyncio.sleep(state.last_delay)
    
    raise state.last_error