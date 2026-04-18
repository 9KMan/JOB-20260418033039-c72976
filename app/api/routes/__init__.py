"""API routes initialization."""

from app.api.routes.connectors import router as connectors_router
from app.api.routes.webhooks import router as webhooks_router
from app.api.routes.health import router as health_router

__all__ = ["connectors_router", "webhooks_router", "health_router"]