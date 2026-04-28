import asyncio
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime
import os

logger = logging.getLogger(__name__)


class SyncWorker:
    def __init__(self):
        self.running = False
        self.sync_interval = 300

    async def start(self):
        self.running = True
        logger.info("Sync worker started")
        while self.running:
            try:
                await self.sync_all()
            except Exception as e:
                logger.error(f"Sync error: {e}")
            await asyncio.sleep(self.sync_interval)

    async def stop(self):
        self.running = False
        logger.info("Sync worker stopped")

    async def sync_all(self):
        logger.info("Starting sync of all connectors")
        providers = ["microsoft", "google", "slack"]
        for provider in providers:
            try:
                await self.sync_provider(provider)
            except Exception as e:
                logger.error(f"Sync {provider} failed: {e}")

    async def sync_provider(self, provider: str):
        from ..connectors.microsoft import MicrosoftConnector
        from ..connectors.google import GoogleConnector
        from ..connectors.slack import SlackConnector

        connectors = {
            "microsoft": MicrosoftConnector,
            "google": GoogleConnector,
            "slack": SlackConnector,
        }

        connector_class = connectors.get(provider)
        if not connector_class:
            logger.warning(f"Unknown provider: {provider}")
            return

        connector = connector_class(
            client_id=os.getenv(f"{provider.upper()}_CLIENT_ID", ""),
            client_secret=os.getenv(f"{provider.upper()}_CLIENT_SECRET", ""),
            tenant_id=os.getenv("MICROSOFT_TENANT_ID", "") if provider == "microsoft" else None,
        )

        resource_types = {
            "microsoft": ["onedrive", "mail"],
            "google": ["drive", "gmail"],
            "slack": ["channels", "files"],
        }

        for resource_type in resource_types.get(provider, []):
            try:
                resources = await connector.list_resources(resource_type)
                logger.info(f"Synced {len(resources)} {resource_type} from {provider}")
                await self._store_resources(provider, resource_type, resources)
            except Exception as e:
                logger.error(f"Sync {provider}/{resource_type} failed: {e}")

    async def _store_resources(self, provider: str, resource_type: str, resources: List[Dict[str, Any]]):
        from ..models.documents import NormalizedDocument
        from datetime import datetime

        for resource in resources:
            doc = NormalizedDocument(
                id=f"{provider}_{resource_type}_{resource.get('id', '')}",
                source_id=resource.get("id", ""),
                source_provider=provider,
                source_type=resource_type,
                title=resource.get("name", resource.get("subject", "Untitled")),
                content_type=resource.get("mimeType", "application/octet-stream"),
                metadata=resource,
                created_at=datetime.utcnow(),
                modified_at=datetime.utcnow(),
            )
            logger.debug(f"Stored document: {doc.id}")

    async def sync_user(self, user_id: str, provider: str):
        logger.info(f"Syncing user {user_id} from {provider}")
        await self.sync_provider(provider)


async def run_sync_worker():
    worker = SyncWorker()
    await worker.start()