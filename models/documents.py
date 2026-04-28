from typing import Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel


class Document(BaseModel):
    id: str
    provider: str
    provider_type: str
    name: str
    mime_type: Optional[str] = None
    size: Optional[int] = None
    created_at: Optional[datetime] = None
    modified_at: Optional[datetime] = None
    web_url: Optional[str] = None
    raw_data: Dict[str, Any] = {}


class NormalizedDocument(BaseModel):
    id: str
    source_id: str
    source_provider: str
    source_type: str
    title: str
    content_type: str
    content_preview: Optional[str] = None
    metadata: Dict[str, Any] = {}
    created_at: datetime
    modified_at: datetime
    accessed_at: Optional[datetime] = None
    owner_id: Optional[str] = None
    shared: bool = False
    tags: list[str] = []

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()