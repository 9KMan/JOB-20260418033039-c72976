from typing import Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, EmailStr


class User(BaseModel):
    id: str
    email: EmailStr
    name: Optional[str] = None
    provider: str
    provider_user_id: str
    avatar_url: Optional[str] = None
    metadata: Dict[str, Any] = {}
    created_at: datetime
    updated_at: datetime


class UserConnection(BaseModel):
    id: str
    user_id: str
    provider: str
    connected: bool = True
    scopes: list[str] = []
    connected_at: datetime
    expires_at: Optional[datetime] = None
    last_sync_at: Optional[datetime] = None
    metadata: Dict[str, Any] = {}

    def is_expired(self) -> bool:
        if not self.expires_at:
            return False
        return datetime.utcnow() >= self.expires_at