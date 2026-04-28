from fastapi import APIRouter, HTTPException, Depends, Query
from typing import List, Optional, Dict, Any
from pydantic import BaseModel
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["connectors"])


class ConnectorStatus(BaseModel):
    provider: str
    connected: bool
    last_sync: Optional[str] = None
    error: Optional[str] = None


class ResourceListResponse(BaseModel):
    resources: List[Dict[str, Any]]
    total: int
    page: Optional[int] = None
    page_size: Optional[int] = None


class OAuthInitResponse(BaseModel):
    authorization_url: str
    state: str


class OAuthCallbackRequest(BaseModel):
    code: str
    state: str


connector_status = {}


@router.get("/connectors/status", response_model=List[ConnectorStatus])
async def get_connectors_status():
    return [
        ConnectorStatus(provider=provider, connected=status.get("connected", False), last_sync=status.get("last_sync"))
        for provider, status in connector_status.items()
    ]


@router.post("/connectors/{provider}/auth")
async def initiate_auth(provider: str, redirect_uri: str = Query(...)):
    from ..auth.oauth import OAuthManager

    oauth = OAuthManager()
    state = f"{provider}_{hash(redirect_uri)}"

    try:
        result = oauth.initiate_flow(provider, redirect_uri, state)
        return OAuthInitResponse(
            authorization_url=result.get("authorization_url", ""),
            state=state
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/connectors/{provider}/callback")
async def handle_callback(provider: str, code: str = Query(...), state: str = Query(...)):
    from ..auth.oauth import OAuthManager

    oauth = OAuthManager()

    try:
        result = await oauth.handle_callback(provider, code, state)
        connector_status[provider] = {"connected": True, "last_sync": None}
        return result
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/connectors/{provider}/resources/{resource_type}")
async def list_resources(
    provider: str,
    resource_type: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
):
    from ..connectors.microsoft import MicrosoftConnector
    from ..connectors.google import GoogleConnector
    from ..connectors.slack import SlackConnector
    import os

    connectors = {
        "microsoft": MicrosoftConnector,
        "google": GoogleConnector,
        "slack": SlackConnector,
    }

    connector_class = connectors.get(provider.lower())
    if not connector_class:
        raise HTTPException(status_code=400, detail=f"Unknown provider: {provider}")

    try:
        connector = connector_class(
            client_id=os.getenv(f"{provider.upper()}_CLIENT_ID", ""),
            client_secret=os.getenv(f"{provider.upper()}_CLIENT_SECRET", ""),
            tenant_id=os.getenv("MICROSOFT_TENANT_ID", "") if provider == "microsoft" else None,
        )

        resources = await connector.list_resources(
            resource_type,
            params={"page": page, "pageSize": page_size}
        )

        return ResourceListResponse(
            resources=resources,
            total=len(resources),
            page=page,
            page_size=page_size
        )
    except Exception as e:
        logger.error(f"Error listing resources: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/connectors/{provider}/resources/{resource_type}/{resource_id}")
async def get_resource(provider: str, resource_type: str, resource_id: str):
    from ..connectors.microsoft import MicrosoftConnector
    from ..connectors.google import GoogleConnector
    from ..connectors.slack import SlackConnector
    import os

    connectors = {
        "microsoft": MicrosoftConnector,
        "google": GoogleConnector,
        "slack": SlackConnector,
    }

    connector_class = connectors.get(provider.lower())
    if not connector_class:
        raise HTTPException(status_code=400, detail=f"Unknown provider: {provider}")

    try:
        connector = connector_class(
            client_id=os.getenv(f"{provider.upper()}_CLIENT_ID", ""),
            client_secret=os.getenv(f"{provider.upper()}_CLIENT_SECRET", ""),
            tenant_id=os.getenv("MICROSOFT_TENANT_ID", "") if provider == "microsoft" else None,
        )

        resource = await connector.get_resource(resource_type, resource_id)
        return resource
    except Exception as e:
        logger.error(f"Error getting resource: {e}")
        raise HTTPException(status_code=500, detail=str(e))