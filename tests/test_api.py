import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock, MagicMock
from pnconnect.api.routes import router, connector_status
from fastapi import FastAPI


@pytest.fixture
def app():
    application = FastAPI()
    application.include_router(router)
    return application


@pytest.fixture
def client(app):
    return TestClient(app)


class TestHealthEndpoints:
    def test_get_connectors_status_empty(self, client):
        response = client.get("/api/v1/connectors/status")
        assert response.status_code == 200
        assert response.json() == []


class TestConnectorRoutes:
    def test_list_resources_unknown_provider(self, client):
        response = client.get("/api/v1/connectors/unknown/resources/files")
        assert response.status_code == 400

    def test_get_resource_unknown_provider(self, client):
        response = client.get("/api/v1/connectors/unknown/resources/files/file123")
        assert response.status_code == 400


if __name__ == "__main__":
    pytest.main([__file__, "-v"])