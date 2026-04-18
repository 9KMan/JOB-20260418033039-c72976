"""
Database connection and session management.

Provides async SQLAlchemy engine and session factory
for the connector framework.
"""

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.config import get_settings

logger = logging.getLogger(__name__)

# Global engine instance
_engine: Optional[AsyncEngine] = None
_session_factory: Optional[async_sessionmaker] = None


async def init_db() -> None:
    """
    Initialize database connection and create tables.
    
    Creates the async engine, session factory, and ensures
    all tables exist. Called on application startup.
    """
    global _engine, _session_factory
    
    settings = get_settings()
    
    # Create async engine
    _engine = create_async_engine(
        settings.database.database_url,
        echo=settings.database.database_echo,
        pool_size=settings.database.database_pool_size,
        max_overflow=settings.database.database_max_overflow,
        pool_pre_ping=True,
    )
    
    # Create session factory
    _session_factory = async_sessionmaker(
        bind=_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    
    logger.info("Database engine and session factory initialized")
    
    # Create tables if needed (for development)
    # In production, use Alembic migrations
    try:
        async with _engine.begin() as conn:
            # Import models to ensure they're registered
            from db.models import Base
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables verified/created")
    except Exception as e:
        logger.warning(f"Could not create tables: {e}")


async def close_db() -> None:
    """Close database connections and cleanup."""
    global _engine, _session_factory
    
    if _engine:
        await _engine.dispose()
        _engine = None
        _session_factory = None
        logger.info("Database connections closed")


async def get_db() -> AsyncIterator[AsyncSession]:
    """
    Get a database session for use in request handlers.
    
    Yields:
        AsyncSession: Database session that auto-closes after use
        
    Usage:
        @app.get("/items")
        async def get_items(db: AsyncSession = Depends(get_db)):
            result = await db.execute(select(Item))
            return result.scalars().all()
    """
    if _session_factory is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    
    async with _session_factory() as session:
        try:
            yield session
        finally:
            await session.close()


@asynccontextmanager
async def get_db_context() -> AsyncIterator[AsyncSession]:
    """
    Get a database session as a context manager.
    
    Useful for background tasks and services that aren't
    handling HTTP requests.
    
    Yields:
        AsyncSession: Database session
    """
    if _session_factory is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    
    async with _session_factory() as session:
        try:
            yield session
        finally:
            await session.close()


async def check_database_health() -> "DatabaseHealthResult":
    """
    Check database connectivity and performance.
    
    Returns:
        DatabaseHealthResult with connection status and latency
    """
    from dataclasses import dataclass
    
    @dataclass
    class DatabaseHealthResult:
        connected: bool
        latency_ms: Optional[float] = None
        error: Optional[str] = None
    
    if _engine is None:
        return DatabaseHealthResult(connected=False, error="Database not initialized")
    
    import time
    start = time.time()
    
    try:
        async with _engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        
        latency = (time.time() - start) * 1000
        return DatabaseHealthResult(connected=True, latency_ms=latency)
        
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return DatabaseHealthResult(connected=False, error=str(e))


async def execute_query(
    query: str,
    params: dict = None,
) -> list:
    """
    Execute a raw SQL query and return results.
    
    Args:
        query: SQL query string
        params: Query parameters
        
    Returns:
        List of result rows
    """
    async with get_db_context() as session:
        result = await session.execute(text(query), params or {})
        
        if result.returns_rows:
            return [dict(row) for row in result.fetchall()]
        else:
            return []


async def execute_scalar(query: str, params: dict = None):
    """
    Execute a query and return a single scalar value.
    
    Args:
        query: SQL query string
        params: Query parameters
        
    Returns:
        Single value from query result
    """
    async with get_db_context() as session:
        result = await session.execute(text(query), params or {})
        return result.scalar()


def get_engine() -> Optional[AsyncEngine]:
    """Get the current engine instance."""
    return _engine


def get_session_factory() -> Optional[async_sessionmaker]:
    """Get the current session factory."""
    return _session_factory