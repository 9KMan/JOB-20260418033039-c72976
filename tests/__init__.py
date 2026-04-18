"""Test suite initialization."""

import pytest
import asyncio
from typing import AsyncGenerator


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
async def db_session():
    """Create a test database session."""
    # In production, would use a test database
    pass


@pytest.fixture
def mock_settings():
    """Mock settings for testing."""
    from app.config import Settings
    
    return Settings(
        app_name="PNOS Connector Framework Test",
        debug=True,
        database={
            "database_url": "postgresql+asyncpg://test:test@localhost:5432/test_pnos",
        }
    )