"""
Webhook handling API endpoints.

Receives and validates webhook events from external services including
Microsoft Graph, Google Workspace, and Slack.
"""

import logging
import hashlib
import hmac
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Header, Request, status
from pydantic import BaseModel, Field

from app.config import get_settings
from webhooks.handler import WebhookHandler, WebhookEvent
from webhooks.handlers.microsoft import MicrosoftWebhookHandler
from webhooks.handlers.google import GoogleWebhookHandler
from webhooks.handlers.slack import SlackWebhookHandler

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


class WebhookResponse(BaseModel):
    """Standard webhook response model."""
    received: bool
    processed: bool
    message: str
    event_id: Optional[str] = None


class MicrosoftWebhookPayload(BaseModel):
    """Microsoft Graph webhook payload model."""
    value: list = Field(..., description="Array of change notifications")


class GoogleWebhookPayload(BaseModel):
    """Google Workspace webhook payload model."""
    message: dict = Field(..., description="Pub/Sub message payload")
    subscription: str = Field(..., description="Subscription name")


class SlackWebhookPayload(BaseModel):
    """Slack webhook payload model."""
    type: str = Field(..., description="Event type")
    challenge: Optional[str] = Field(None, description="URL verification challenge")
    team_id: Optional[str] = Field(None, description="Team ID")
    event: Optional[dict] = None


@router.get("/microsoft/verify", name="microsoft_webhook_verify")
async def microsoft_verify(
    validation_token: str,
    schema: str = "http://schemas.microsoft.com/online/dashboard/2012/03/manifest",
) -> str:
    """
    Microsoft webhook URL verification endpoint.
    
    Microsoft Graph sends a validation token when subscribing to webhooks.
    This endpoint responds with the validation token to confirm ownership.
    
    Args:
        validation_token: Token provided by Microsoft for verification
        schema: Subscription schema identifier
        
    Returns:
        The validation token as plain text response
    """
    logger.info("Microsoft webhook verification request received")
    return validation_token


@router.post("/microsoft", response_model=WebhookResponse)
async def microsoft_webhook(
    request: Request,
    payload: MicrosoftWebhookPayload,
    x_ms_client_request_id: Optional[str] = Header(None),
    x_ms_transmission_id: Optional[str] = Header(None),
) -> WebhookResponse:
    """
    Handle Microsoft Graph webhook events.
    
    Receives change notifications for Outlook, OneDrive, SharePoint,
    and other Microsoft 365 services.
    
    Args:
        request: FastAPI request object
        payload: Microsoft Graph webhook payload
        x_ms_client_request_id: Microsoft request tracking ID
        x_ms_transmission_id: Microsoft transmission ID
        
    Returns:
        WebhookResponse indicating receipt and processing status
    """
    logger.info(
        f"Microsoft webhook received: transmission_id={x_ms_transmission_id}, "
        f"request_id={x_ms_client_request_id}"
    )
    
    try:
        handler = MicrosoftWebhookHandler()
        events = handler.parse_notifications(payload.value)
        
        for event in events:
            await handler.process_event(event)
        
        return WebhookResponse(
            received=True,
            processed=True,
            message=f"Processed {len(events)} notifications",
            event_id=x_ms_transmission_id,
        )
    except Exception as e:
        logger.error(f"Error processing Microsoft webhook: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Webhook processing failed: {str(e)}"
        )


@router.get("/google/verify", name="google_webhook_verify")
async def google_verify(
    hub_mode: str,
    hub_topic: str,
    hub_challenge: str,
    hub_lease_seconds: Optional[int] = None,
) -> str:
    """
    Google Pub/Sub webhook URL verification.
    
    Google verifies webhook endpoint ownership before delivering messages.
    
    Args:
        hub_mode: Subscription mode (subscribe/unsubscribe)
        hub_topic: Topic being subscribed to
        hub_challenge: Verification challenge to return
        hub_lease_seconds: Subscription lease duration
        
    Returns:
        The challenge string to confirm verification
    """
    logger.info(f"Google webhook verification: mode={hub_mode}, topic={hub_topic}")
    
    if hub_mode == "subscribe":
        if hub_lease_seconds:
            logger.info(f"Google subscription lease: {hub_lease_seconds} seconds")
        return hub_challenge
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported hub.mode: {hub_mode}"
        )


@router.post("/google", response_model=WebhookResponse)
async def google_webhook(
    request: Request,
    payload: GoogleWebhookPayload,
) -> WebhookResponse:
    """
    Handle Google Workspace webhook events.
    
    Receives push notifications from Google Drive and Gmail via
    Google Cloud Pub/Sub.
    
    Args:
        request: FastAPI request object
        payload: Google Pub/Sub webhook payload
        
    Returns:
        WebhookResponse indicating receipt and processing status
    """
    logger.info(f"Google webhook received for subscription: {payload.subscription}")
    
    try:
        handler = GoogleWebhookHandler()
        event = handler.parse_message(payload.message)
        
        if event:
            await handler.process_event(event)
            return WebhookResponse(
                received=True,
                processed=True,
                message="Event processed successfully",
                event_id=event.event_id,
            )
        else:
            return WebhookResponse(
                received=True,
                processed=False,
                message="No event data found in message",
            )
    except Exception as e:
        logger.error(f"Error processing Google webhook: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Webhook processing failed: {str(e)}"
        )


@router.post("/slack", response_model=WebhookResponse)
async def slack_webhook(
    request: Request,
    payload: SlackWebhookPayload,
    x_slack_signature: Optional[str] = Header(None),
    x_slack_request_timestamp: Optional[str] = Header(None),
) -> WebhookResponse:
    """
    Handle Slack webhook events.
    
    Receives event callbacks and interactive payloads from Slack.
    Validates request signatures to ensure authenticity.
    
    Args:
        request: FastAPI request object
        payload: Slack webhook payload
        x_slack_signature: Slack request signature for verification
        x_slack_request_timestamp: Request timestamp for replay protection
        
    Returns:
        WebhookResponse indicating receipt and processing status
    """
    settings = get_settings()
    
    # Handle URL verification challenge
    if payload.type == "url_verification":
        logger.info("Slack URL verification challenge received")
        if payload.challenge:
            return WebhookResponse(
                received=True,
                processed=True,
                message="Challenge accepted",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing challenge in url_verification request"
        )
    
    # Validate signature if signing secret is configured
    if settings.slack.slack_signing_secret and x_slack_signature and x_slack_request_timestamp:
        body = await request.body()
        if not validate_slack_signature(
            signing_secret=settings.slack.slack_signing_secret,
            timestamp=x_slack_request_timestamp,
            body=body,
            signature=x_slack_signature,
        ):
            logger.warning("Slack webhook signature validation failed")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid webhook signature"
            )
    
    logger.info(f"Slack webhook received: type={payload.type}, team={payload.team_id}")
    
    try:
        handler = SlackWebhookHandler()
        
        if payload.event:
            event = handler.parse_event(payload.event)
            if event:
                await handler.process_event(event)
                return WebhookResponse(
                    received=True,
                    processed=True,
                    message="Event processed successfully",
                    event_id=event.event_id,
                )
        
        return WebhookResponse(
            received=True,
            processed=True,
            message="Event acknowledged",
        )
    except Exception as e:
        logger.error(f"Error processing Slack webhook: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Webhook processing failed: {str(e)}"
        )


@router.post("/slack/interactive", response_model=WebhookResponse)
async def slack_interactive(
    request: Request,
    payload: dict,
    x_slack_signature: Optional[str] = Header(None),
    x_slack_request_timestamp: Optional[str] = Header(None),
) -> WebhookResponse:
    """
    Handle Slack interactive components.
    
    Processes interactive payloads from Slack including button clicks,
    select menus, and modal submissions.
    
    Args:
        request: FastAPI request object
        payload: Slack interactive payload
        x_slack_signature: Slack request signature
        x_slack_request_timestamp: Request timestamp
        
    Returns:
        WebhookResponse indicating receipt and processing status
    """
    settings = get_settings()
    
    # Validate signature
    if settings.slack.slack_signing_secret and x_slack_signature and x_slack_request_timestamp:
        body = await request.body()
        if not validate_slack_signature(
            signing_secret=settings.slack.slack_signing_secret,
            timestamp=x_slack_request_timestamp,
            body=body,
            signature=x_slack_signature,
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid webhook signature"
            )
    
    logger.info(f"Slack interactive webhook received: type={payload.get('type')}")
    
    try:
        handler = SlackWebhookHandler()
        await handler.process_interactive_payload(payload)
        
        return WebhookResponse(
            received=True,
            processed=True,
            message="Interactive payload processed",
        )
    except Exception as e:
        logger.error(f"Error processing Slack interactive: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Interactive processing failed: {str(e)}"
        )


def validate_slack_signature(
    signing_secret: str,
    timestamp: str,
    body: bytes,
    signature: str,
) -> bool:
    """
    Validate Slack webhook request signature.
    
    Uses HMAC-SHA256 to verify that the request came from Slack
    and hasn't been replayed with an old timestamp.
    
    Args:
        signing_secret: Application signing secret
        timestamp: Request timestamp string
        body: Raw request body bytes
        signature: Slack signature to validate
        
    Returns:
        True if signature is valid, False otherwise
    """
    # Check timestamp to prevent replay attacks (5 minute window)
    try:
        ts = int(timestamp)
        current_time = int(time.time())
        if abs(current_time - ts) > 300:
            logger.warning(f"Slack signature timestamp too old: {ts}")
            return False
    except ValueError:
        return False
    
    # Create expected signature
    base_string = f"v0:{timestamp}:{body.decode('utf-8')}"
    expected_signature = "v0=" + hmac.new(
        signing_secret.encode(),
        base_string.encode(),
        hashlib.sha256
    ).hexdigest()
    
    # Constant-time comparison to prevent timing attacks
    return hmac.compare_digest(expected_signature, signature)


@router.get("/salesforce", name="salesforce_webhook_verify")
async def salesforce_verify(
    challenge: str,
    hub_channel: Optional[str] = Header(None),
) -> str:
    """
    Salesforce webhook URL verification.
    
    Salesforce uses a different verification mechanism based on
    the Connected App settings.
    
    Args:
        challenge: Verification challenge string
        hub_channel: Salesforce hub channel header
        
    Returns:
        The challenge string to confirm verification
    """
    logger.info(f"Salesforce webhook verification: channel={hub_channel}")
    return challenge


@router.post("/salesforce", response_model=WebhookResponse)
async def salesforce_webhook(
    request: Request,
    payload: dict,
) -> WebhookResponse:
    """
    Handle Salesforce webhook events.
    
    Receives platform events and outbound messages from Salesforce.
    
    Args:
        request: FastAPI request object
        payload: Salesforce webhook payload
        
    Returns:
        WebhookResponse indicating receipt and processing status
    """
    logger.info(f"Salesforce webhook received")
    
    try:
        # Parse Salesforce event structure
        event = parse_salesforce_event(payload)
        if event:
            handler = WebhookHandler()
            await handler.process_event(event)
            
            return WebhookResponse(
                received=True,
                processed=True,
                message="Event processed",
                event_id=event.event_id,
            )
        
        return WebhookResponse(
            received=True,
            processed=True,
            message="Event acknowledged",
        )
    except Exception as e:
        logger.error(f"Error processing Salesforce webhook: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Webhook processing failed: {str(e)}"
        )


def parse_salesforce_event(payload: dict) -> Optional[WebhookEvent]:
    """Parse Salesforce webhook payload into standardized event format."""
    try:
        # Salesforce sends different payload structures
        if "sobject" in payload:
            # Platform event structure
            return WebhookEvent(
                event_id=payload.get("schema", "") + ":" + payload.get("sobject", {}).get("Id", ""),
                event_type="salesforce_platform_event",
                source="salesforce",
                data=payload,
                timestamp=None,
            )
        elif "Id" in payload:
            # Outbound message structure
            return WebhookEvent(
                event_id=payload["Id"],
                event_type="salesforce_outbound_message",
                source="salesforce",
                data=payload,
                timestamp=None,
            )
    except Exception as e:
        logger.warning(f"Failed to parse Salesforce event: {e}")
    
    return None