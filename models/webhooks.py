from typing import Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel
import hashlib
import hmac


class WebhookEvent(BaseModel):
    id: str
    provider: str
    event_type: str
    payload: Dict[str, Any]
    received_at: datetime
    processed: bool = False
    processed_at: Optional[datetime] = None
    error: Optional[str] = None


class WebhookSubscription(BaseModel):
    id: str
    provider: str
    callback_url: str
    event_types: list[str]
    secret: str
    active: bool = True
    created_at: datetime
    expires_at: Optional[datetime] = None

    def verify_signature(self, payload: bytes, signature: str) -> bool:
        expected = hmac.new(
            self.secret.encode(),
            payload,
            hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(f"sha256={expected}", signature)


class WebhookProcessor:
    def __init__(self):
        self.queue: list[WebhookEvent] = []

    async def enqueue(self, event: WebhookEvent) -> None:
        self.queue.append(event)

    async def process_next(self) -> Optional[WebhookEvent]:
        if not self.queue:
            return None
        event = self.queue.pop(0)
        event.processed = True
        event.processed_at = datetime.utcnow()
        return event

    async def process_all(self) -> list[WebhookEvent]:
        processed = []
        while self.queue:
            event = await self.process_next()
            if event:
                processed.append(event)
        return processed