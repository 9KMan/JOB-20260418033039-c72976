"""
Pytest configuration and fixtures.

Provides common test fixtures and configuration for all tests.
"""

import pytest
import asyncio
from typing import AsyncGenerator, Dict, Any
from unittest.mock import MagicMock, AsyncMock

from fastapi.testclient import TestClient
from httpx import AsyncClient


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def mock_tenant_id() -> str:
    """Mock tenant ID for testing."""
    return "test_tenant_123"


@pytest.fixture
def mock_credentials() -> Dict[str, str]:
    """Mock OAuth credentials for testing."""
    return {
        "access_token": "test_access_token_123",
        "refresh_token": "test_refresh_token_456",
    }


@pytest.fixture
def mock_connector_config() -> Dict[str, Any]:
    """Mock connector configuration for testing."""
    return {
        "timeout_seconds": 30,
        "max_retries": 3,
        "retry_delay_seconds": 1.0,
    }


@pytest.fixture
def mock_http_response():
    """Mock successful HTTP response."""
    response = MagicMock()
    response.status_code = 200
    response.headers = {"X-RateLimit-Remaining": "45"}
    response.json.return_value = {"id": "123", "name": "Test"}
    response.content = b"test content"
    return response


@pytest.fixture
def mock_http_error_response():
    """Mock HTTP error response."""
    response = MagicMock()
    response.status_code = 429
    response.headers = {"Retry-After": "60"}
    response.json.return_value = {"error": {"code": "rate_limit_exceeded", "message": "Too many requests"}}
    return response


@pytest.fixture
def mock_oauth_token():
    """Mock OAuth token."""
    from core.auth.base import OAuthToken
    import time
    
    return OAuthToken(
        access_token="test_access_token",
        token_type="Bearer",
        expires_in=3600,
        expires_at=time.time() + 3600,
        refresh_token="test_refresh_token",
        scope=["read", "write"],
    )


@pytest.fixture
async def test_app():
    """Create test FastAPI application."""
    from app.main import create_app
    from app.config import Settings
    
    settings = Settings(
        app_name="PNOS Connector Framework Test",
        debug=True,
    )
    
    app = create_app(settings)
    return app


@pytest.fixture
async def test_client(test_app) -> AsyncGenerator[AsyncClient, None]:
    """Create async test client."""
    async with AsyncClient(app=test_app, base_url="http://test") as client:
        yield client


@pytest.fixture
def mock_connector_result():
    """Mock successful connector result."""
    from connectors.base import ConnectorResult
    
    return ConnectorResult.success_result(
        data={"id": "test123", "name": "Test Resource"},
        rate_limit_remaining=45,
    )


@pytest.fixture
def mock_connector_error_result():
    """Mock error connector result."""
    from connectors.base import ConnectorResult
    
    return ConnectorResult.error_result("Test error occurred", retry_after=60)


@pytest.fixture
def sample_webhook_payload_microsoft():
    """Sample Microsoft Graph webhook payload."""
    return {
        "value": [
            {
                "subscriptionId": "test_sub_123",
                "changeType": "created",
                "resource": "me/drive/items/test_file_123",
                "tenantId": "test_tenant",
                "clientState": "test_client_state",
                "subscriptionExpirationDateTime": "2024-12-31T23:59:59Z",
            }
        ]
    }


@pytest.fixture
def sample_webhook_payload_google():
    """Sample Google Pub/Sub webhook payload."""
    import base64
    import json
    
    message_data = json.dumps({
        "id": "test_message_123",
        "type": "OBJECT_CREATE",
        "resource": "projects/test-project/drives/test-drive",
    })
    
    return {
        "message": {
            "data": base64.b64encode(message_data.encode()).decode(),
            "attributes": {
                "eventType": "OBJECT_CREATE",
                "resource": "projects/test-project/drives/test-drive",
            },
            "messageId": "test_message_123",
            "publishTime": "2024-01-15T10:30:00Z",
        }
    }


@pytest.fixture
def sample_webhook_payload_slack():
    """Sample Slack webhook payload."""
    return {
        "type": "event_callback",
        "team_id": "test_team_123",
        "event": {
            "type": "message",
            "team": "test_team_123",
            "channel": "test_channel_123",
            "user": "test_user_123",
            "text": "Hello, world!",
            "ts": "1234567890.123456",
        }
    }


@pytest.fixture
def mock_rate_limit_headers():
    """Mock rate limit headers."""
    return {
        "X-RateLimit-Limit": "60",
        "X-RateLimit-Remaining": "45",
        "X-RateLimit-Reset": "1705320000",
    }