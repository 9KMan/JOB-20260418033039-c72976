"""
FastAPI application entry point for PNOS Connector Framework.

Initializes the ASGI application with middleware, routers, and lifecycle handlers.
"""

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings, Settings
from app.api.routes import connectors, webhooks, health
from core.middleware.audit import AuditMiddleware
from core.middleware.rate_limit import RateLimitMiddleware
from db.database import init_db, close_db

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Application lifespan manager.
    
    Handles startup and shutdown events for database connections
    and any background tasks.
    """
    settings = get_settings()
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")
    
    # Initialize database
    try:
        await init_db()
        logger.info("Database initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        raise
    
    yield
    
    # Cleanup
    logger.info("Shutting down application")
    await close_db()
    logger.info("Database connections closed")


def create_app(settings: Settings = None) -> FastAPI:
    """
    Application factory function.
    
    Creates and configures the FastAPI application with all middleware,
    routers, and exception handlers.
    
    Args:
        settings: Optional Settings instance. If not provided, loads from environment.
        
    Returns:
        FastAPI: Configured application instance
    """
    if settings is None:
        settings = get_settings()
    
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="""
        Enterprise connector integration framework providing unified access
        to Microsoft 365, Google Workspace, Slack, Salesforce, HubSpot, and SAP.
        
        ## Features
        
        - **Multi-Connector Support**: Microsoft (OneDrive, Outlook, SharePoint), 
          Google (Drive, Gmail), Slack, Salesforce, HubSpot, SAP
        - **OAuth2 Authentication**: Secure OAuth flows for Microsoft, Google, and Slack
        - **Rate Limit Management**: Automatic retry with exponential backoff
        - **Multi-Tenant Security**: Tenant isolation with audit logging
        - **Webhook Support**: Real-time event handling from all connectors
        - **Async Operations**: Full async/await support for high performance
        """,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    
    # Add CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=settings.cors_allow_methods,
        allow_headers=settings.cors_allow_headers,
    )
    
    # Add audit middleware (must be first to capture all requests)
    app.add_middleware(AuditMiddleware)
    
    # Add rate limiting middleware
    if settings.rate_limit.rate_limit_enabled:
        app.add_middleware(
            RateLimitMiddleware,
            requests_per_minute=settings.rate_limit.rate_limit_requests_per_minute,
            burst_size=settings.rate_limit.rate_limit_burst_size,
        )
    
    # Register exception handlers
    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
        """Handle ValueError exceptions with 422 response."""
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": str(exc), "type": "validation_error"},
        )
    
    @app.exception_handler(RuntimeError)
    async def runtime_error_handler(request: Request, exc: RuntimeError) -> JSONResponse:
        """Handle RuntimeError exceptions with 500 response."""
        logger.error(f"Runtime error: {exc}", exc_info=True)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal error occurred", "type": "internal_error"},
        )
    
    # Include routers with API versioning
    api_v1_prefix = "/api/v1"
    
    app.include_router(
        health.router,
        tags=["Health"]
    )
    app.include_router(
        connectors.router,
        prefix=api_v1_prefix,
        tags=["Connectors"]
    )
    app.include_router(
        webhooks.router,
        prefix=api_v1_prefix,
        tags=["Webhooks"]
    )
    
    # Root endpoint
    @app.get("/", tags=["Root"])
    async def root() -> dict:
        """Root endpoint returning service information."""
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "status": "operational",
            "docs": "/docs",
        }
    
    return app


# Create application instance
app = create_app()


if __name__ == "__main__":
    import uvicorn
    
    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.debug,
        log_level="debug" if settings.debug else "info",
    )