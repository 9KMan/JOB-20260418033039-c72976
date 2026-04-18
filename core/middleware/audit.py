"""
Audit logging middleware.

Captures and logs all API requests with full context for
security auditing and compliance.
"""

import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Callable, Dict, Optional

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from core.models.audit import AuditAction, AuditSeverity, AuditEvent

logger = logging.getLogger(__name__)


class AuditMiddleware(BaseHTTPMiddleware):
    """
    Audit logging middleware for FastAPI.
    
    Intercepts all requests and logs audit events with:
    - Request details (method, path, headers)
    - Authentication context (tenant, user)
    - Response status and timing
    - Correlation ID for request tracing
    
    Sensitive data in headers and body is redacted.
    """
    
    SENSITIVE_HEADERS: set = {
        "authorization",
        "x-api-key",
        "x-auth-token",
        "cookie",
        "set-cookie",
    }
    
    SENSITIVE_FIELDS: set = {
        "password",
        "secret",
        "token",
        "api_key",
        "access_token",
        "refresh_token",
    }
    
    def __init__(
        self,
        app: ASGIApp,
        exclude_paths: set = None,
        include_request_body: bool = True,
        include_response_body: bool = False,
    ):
        """
        Initialize audit middleware.
        
        Args:
            app: ASGI application
            exclude_paths: Set of paths to exclude from audit
            include_request_body: Whether to capture request body
            include_response_body: Whether to capture response body
        """
        super().__init__(app)
        self.exclude_paths = exclude_paths or {
            "/health",
            "/ready",
            "/live",
            "/metrics",
            "/docs",
            "/redoc",
            "/openapi.json",
        }
        self.include_request_body = include_request_body
        self.include_response_body = include_response_body
    
    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        """
        Process request and capture audit information.
        
        Args:
            request: Incoming HTTP request
            call_next: Next middleware/handler in chain
            
        Returns:
            HTTP response with audit metadata
        """
        # Skip excluded paths
        if self._should_skip(request.url.path):
            return await call_next(request)
        
        # Generate correlation ID
        correlation_id = str(uuid.uuid4())
        request.state.correlation_id = correlation_id
        
        # Record start time
        start_time = time.time()
        
        # Extract audit information from request
        audit_data = await self._extract_audit_data(request, correlation_id)
        
        # Process request
        try:
            response = await call_next(request)
            
            # Calculate duration
            duration_ms = int((time.time() - start_time) * 1000)
            
            # Build audit event
            event = self._build_audit_event(
                audit_data=audit_data,
                request=request,
                response=response,
                duration_ms=duration_ms,
                correlation_id=correlation_id,
            )
            
            # Log the event
            await self._log_audit_event(event)
            
            # Add correlation ID to response headers
            response.headers["X-Correlation-ID"] = correlation_id
            
            return response
            
        except Exception as e:
            # Log error event
            duration_ms = int((time.time() - start_time) * 1000)
            
            event = self._build_audit_event(
                audit_data=audit_data,
                request=request,
                response=None,
                duration_ms=duration_ms,
                correlation_id=correlation_id,
                error=str(e),
            )
            
            await self._log_audit_event(event)
            raise
    
    def _should_skip(self, path: str) -> bool:
        """Check if path should be skipped from audit."""
        for excluded in self.exclude_paths:
            if path.startswith(excluded):
                return True
        return False
    
    async def _extract_audit_data(
        self,
        request: Request,
        correlation_id: str,
    ) -> Dict:
        """Extract audit-relevant data from request."""
        # Get tenant and user from request state (set by auth middleware)
        tenant_id = getattr(request.state, "tenant_id", "anonymous")
        user_id = getattr(request.state, "user_id", None)
        
        # Get client IP
        client_ip = self._get_client_ip(request)
        
        # Build base audit data
        return {
            "tenant_id": tenant_id or "anonymous",
            "user_id": user_id,
            "ip_address": client_ip,
            "user_agent": request.headers.get("user-agent"),
            "correlation_id": correlation_id,
            "method": request.method,
            "path": request.url.path,
            "query_string": str(request.url.query) if request.url.query else None,
        }
    
    def _get_client_ip(self, request: Request) -> str:
        """Extract client IP from request headers."""
        # Check X-Forwarded-For header first (for proxied requests)
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        
        # Check X-Real-IP header
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip
        
        # Fall back to direct client host
        if request.client:
            return request.client.host
        
        return "unknown"
    
    def _build_audit_event(
        self,
        audit_data: Dict,
        request: Request,
        response: Optional[Response],
        duration_ms: int,
        correlation_id: str,
        error: Optional[str] = None,
    ) -> AuditEvent:
        """Build audit event from request/response data."""
        # Determine action from HTTP method and path
        action = self._determine_action(request.method, request.url.path)
        
        # Determine severity
        if error:
            severity = AuditSeverity.ERROR
        elif response and response.status_code >= 500:
            severity = AuditSeverity.ERROR
        elif response and response.status_code >= 400:
            severity = AuditSeverity.WARNING
        else:
            severity = AuditSeverity.INFO
        
        # Extract request body if enabled
        request_body = None
        if self.include_request_body and request.method in ("POST", "PUT", "PATCH"):
            try:
                body = await request.body()
                if body:
                    request_body = self._redact_sensitive_data(
                        self._parse_body(body)
                    )
            except Exception:
                pass
        
        # Build event
        return AuditEvent(
            event_id=correlation_id,
            timestamp=datetime.now(timezone.utc),
            action=action,
            severity=severity,
            tenant_id=audit_data["tenant_id"],
            user_id=audit_data["user_id"],
            resource_type=self._get_resource_type(request.url.path),
            description=f"{request.method} {request.url.path}",
            request_method=request.method,
            request_path=request.url.path,
            request_body=request_body,
            response_status=response.status_code if response else None,
            ip_address=audit_data["ip_address"],
            user_agent=audit_data["user_agent"],
            correlation_id=correlation_id,
            success=error is None and (response is None or response.status_code < 400),
            error_message=error,
            duration_ms=duration_ms,
        )
    
    def _determine_action(self, method: str, path: str) -> AuditAction:
        """Determine audit action from HTTP method and path."""
        # Map HTTP methods and paths to audit actions
        if "/connectors" in path:
            if method == "POST":
                return AuditAction.CONNECTOR_CREATE
            elif method == "GET":
                return AuditAction.CONNECTOR_READ
            elif method in ("PUT", "PATCH"):
                return AuditAction.CONNECTOR_UPDATE
            elif method == "DELETE":
                return AuditAction.CONNECTOR_DELETE
        elif "/webhooks" in path:
            if method == "POST":
                return AuditAction.WEBHOOK_RECEIVE
        elif "/auth" in path:
            if method == "POST":
                if "login" in path:
                    return AuditAction.AUTH_LOGIN
                elif "logout" in path:
                    return AuditAction.AUTH_LOGOUT
                elif "refresh" in path:
                    return AuditAction.AUTH_TOKEN_REFRESH
        
        # Default to generic action
        return AuditAction.CONNECTOR_READ
    
    def _get_resource_type(self, path: str) -> str:
        """Determine resource type from URL path."""
        if "/connectors" in path:
            return "connector"
        elif "/webhooks" in path:
            return "webhook"
        elif "/auth" in path:
            return "auth"
        elif "/tenants" in path:
            return "tenant"
        else:
            return "unknown"
    
    def _redact_sensitive_data(self, data: Dict) -> Dict:
        """Redact sensitive fields from dictionary."""
        if not isinstance(data, dict):
            return data
        
        redacted = {}
        for key, value in data.items():
            if key.lower() in self.SENSITIVE_FIELDS:
                redacted[key] = "[REDACTED]"
            elif isinstance(value, dict):
                redacted[key] = self._redact_sensitive_data(value)
            elif isinstance(value, list):
                redacted[key] = [
                    self._redact_sensitive_data(item) if isinstance(item, dict) else item
                    for item in value
                ]
            else:
                redacted[key] = value
        
        return redacted
    
    def _parse_body(self, body: bytes) -> Optional[Dict]:
        """Parse request body as JSON."""
        try:
            import json
            return json.loads(body.decode("utf-8"))
        except Exception:
            return None
    
    async def _log_audit_event(self, event: AuditEvent) -> None:
        """
        Log audit event.
        
        In production, this would send to an audit logging service
        or write to a secure audit log table. Here we use the
        standard logging framework.
        
        Args:
            event: AuditEvent to log
        """
        # Build log message
        log_data = {
            "event_id": event.event_id,
            "action": event.action.value,
            "tenant_id": event.tenant_id,
            "user_id": event.user_id,
            "method": event.request_method,
            "path": event.request_path,
            "status": event.response_status,
            "duration_ms": event.duration_ms,
            "success": event.success,
        }
        
        # Log at appropriate level based on severity
        if event.severity == AuditSeverity.CRITICAL or event.severity == AuditSeverity.ERROR:
            logger.error(f"AUDIT: {event.description}", extra=log_data)
        elif event.severity == AuditSeverity.WARNING:
            logger.warning(f"AUDIT: {event.description}", extra=log_data)
        else:
            logger.info(f"AUDIT: {event.description}", extra=log_data)