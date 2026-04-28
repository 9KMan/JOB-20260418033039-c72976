import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from pnconnect.connectors.base import Connector, ConnectorError, RateLimitError, AuthenticationError
from pnconnect.connectors.microsoft import MicrosoftConnector
from pnconnect.connectors.google import GoogleConnector
from pnconnect.connectors.slack import SlackConnector
from pnconnect.connectors.sap import SAPConnector


class TestBaseConnector:
    def test_is_token_expired_true_when_no_token(self):
        class TestConnector(Connector):
            async def authenticate(self, code=None, redirect_uri=None):
                pass

            async def list_resources(self, resource_type, **kwargs):
                pass

            async def get_resource(self, resource_type, resource_id):
                pass

            async def watch(self, changes):
                pass

        connector = TestConnector("client_id", "client_secret")
        assert connector._is_token_expired() is True

    def test_is_token_expired_false_when_token_valid(self):
        from datetime import datetime, timedelta

        class TestConnector(Connector):
            async def authenticate(self, code=None, redirect_uri=None):
                pass

            async def list_resources(self, resource_type, **kwargs):
                pass

            async def get_resource(self, resource_type, resource_id):
                pass

            async def watch(self, changes):
                pass

        connector = TestConnector("client_id", "client_secret")
        connector.token_expires_at = datetime.utcnow() + timedelta(hours=1)
        assert connector._is_token_expired() is False


class TestMicrosoftConnector:
    @pytest.fixture
    def connector(self):
        return MicrosoftConnector(
            client_id="test_client_id",
            client_secret="test_client_secret",
            tenant_id="test_tenant_id"
        )

    def test_init(self, connector):
        assert connector.client_id == "test_client_id"
        assert connector.tenant_id == "test_tenant_id"

    def test_get_authorization_url(self, connector):
        result = connector._get_authorization_url("http://localhost/callback")
        assert "authorization_url" in result
        assert "client_id=test_client_id" in result["authorization_url"]


class TestGoogleConnector:
    @pytest.fixture
    def connector(self):
        return GoogleConnector(
            client_id="test_client_id",
            client_secret="test_client_secret"
        )

    def test_init(self, connector):
        assert connector.client_id == "test_client_id"

    def test_get_authorization_url(self, connector):
        result = connector._get_authorization_url("http://localhost/callback")
        assert "authorization_url" in result
        assert "client_id=test_client_id" in result["authorization_url"]


class TestSlackConnector:
    @pytest.fixture
    def connector(self):
        return SlackConnector(
            client_id="test_client_id",
            client_secret="test_client_secret"
        )

    def test_init(self, connector):
        assert connector.client_id == "test_client_id"

    def test_get_authorization_url(self, connector):
        result = connector._get_authorization_url("http://localhost/callback")
        assert "authorization_url" in result


class TestSAPConnector:
    @pytest.fixture
    def connector(self):
        return SAPConnector(
            client_id="test_client_id",
            client_secret="test_client_secret",
            base_url="https://sap.example.com"
        )

    def test_init(self, connector):
        assert connector.client_id == "test_client_id"
        assert connector.base_url == "https://sap.example.com"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])