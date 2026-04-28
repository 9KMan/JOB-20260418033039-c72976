from fastapi import APIRouter, HTTPException, Request, Query
from typing import Dict, Any
from pydantic import BaseModel
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


class WebhookPayload(BaseModel):
    provider: str
    event_type: str
    data: Dict[str, Any]


class WebhookChallengeResponse(BaseModel):
    challenge: str


@router.api_route("/{provider}", methods=["GET", "POST"])
async def handle_webhook(provider: str, request: Request):
    from ..models.webhooks import WebhookEvent, WebhookProcessor
    from datetime import datetime

    body = await request.body()

    if provider == "slack":
        from ..connectors.slack import SlackConnector
        import os

        connector = SlackConnector(
            client_id=os.getenv("SLACK_CLIENT_ID", ""),
            client_secret=os.getenv("SLACK_CLIENT_SECRET", ""),
        )

        changes = await request.json()
        result = await connector.watch(changes)

        if result and "challenge" in result:
            return {"challenge": result["challenge"]}

    elif provider == "microsoft":
        from ..connectors.microsoft import MicrosoftConnector
        import os

        connector = MicrosoftConnector(
            client_id=os.getenv("MICROSOFT_CLIENT_ID", ""),
            client_secret=os.getenv("MICROSOFT_CLIENT_SECRET", ""),
            tenant_id=os.getenv("MICROSOFT_TENANT_ID", ""),
        )

        changes = await request.json()
        await connector.watch(changes)

    elif provider == "google":
        from ..connectors.google import GoogleConnector
        import os

        connector = GoogleConnector(
            client_id=os.getenv("GOOGLE_CLIENT_ID", ""),
            client_secret=os.getenv("GOOGLE_CLIENT_SECRET", ""),
        )

        changes = await request.json()
        await connector.watch(changes)

    else:
        logger.warning(f"Unknown webhook provider: {provider}")

    event = WebhookEvent(
        id=f"{provider}_{datetime.utcnow().timestamp()}",
        provider=provider,
        event_type="unknown",
        payload={},
        received_at=datetime.utcnow(),
    )

    processor = WebhookProcessor()
    await processor.enqueue(event)

    return {"status": "received"}


@router.get("/challenge/{provider}")
async def webhook_challenge(provider: str, challenge: str = Query(...)):
    return {"challenge": challenge}