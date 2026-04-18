"""
Health check API endpoints.

Provides health and readiness probes for Kubernetes/orchestration systems.
"""

import logging
from datetime import datetime, timezone
from typing import Dict, Any

from fastapi import APIRouter, status
from pydantic import BaseModel

from app.config import get_settings
from db.database import check_database_health

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    """Health check response model."""
    status: str
    timestamp: str
    version: str
    service: str


class ReadinessResponse(BaseModel):
    """Readiness check response model."""
    ready: bool
    checks: Dict[str, Any]
    timestamp: str


class DatabaseHealth(BaseModel):
    """Database health details."""
    connected: bool
    latency_ms: float | None = None
    error: str | None = None


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check",
    description="Basic health check returning service status. No dependencies checked.",
)
async def health_check() -> HealthResponse:
    """
    Basic health check endpoint.
    
    Returns immediately without checking external dependencies.
    Use /ready for comprehensive readiness verification.
    
    Returns:
        HealthResponse with basic service information
    """
    settings = get_settings()
    return HealthResponse(
        status="healthy",
        timestamp=datetime.now(timezone.utc).isoformat(),
        version=settings.app_version,
        service=settings.app_name,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness check",
    description="Comprehensive readiness check including database connectivity.",
)
async def readiness_check() -> ReadinessResponse:
    """
    Comprehensive readiness check.
    
    Verifies all critical dependencies are accessible and the service
    is ready to handle requests.
    
    Returns:
        ReadinessResponse with detailed check results
    """
    checks = {}
    all_ready = True
    
    # Check database connectivity
    db_health = await check_database_health()
    checks["database"] = {
        "connected": db_health.connected,
        "latency_ms": db_health.latency_ms,
        "error": db_health.error,
    }
    if not db_health.connected:
        all_ready = False
    
    # Add more dependency checks here as needed
    # checks["redis"] = await check_redis_health()
    # checks["external_api"] = await check_external_api_health()
    
    return ReadinessResponse(
        ready=all_ready,
        checks=checks,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.get(
    "/live",
    status_code=status.HTTP_200_OK,
    summary="Liveness probe",
    description="Kubernetes liveness probe endpoint.",
)
async def liveness() -> Dict[str, str]:
    """
    Kubernetes liveness probe.
    
    Returns 200 if the application process is alive.
    Used by Kubernetes to determine if the pod should be restarted.
    
    Returns:
        Simple status dict
    """
    return {"status": "alive"}


@router.get(
    "/metrics",
    summary="Service metrics",
    description="Prometheus-compatible metrics endpoint.",
)
async def metrics() -> Dict[str, Any]:
    """
    Service metrics endpoint.
    
    Returns basic metrics in a format compatible with
    Prometheus scraping.
    
    Returns:
        Metrics dictionary with service statistics
    """
    settings = get_settings()
    
    # In production, this would integrate with prometheus_client
    # For now, return basic service metrics
    return {
        "service_name": settings.app_name,
        "service_version": settings.app_version,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "metrics": {
            "uptime_seconds": 0,  # Would track actual uptime
            "requests_total": 0,
            "errors_total": 0,
        }
    }