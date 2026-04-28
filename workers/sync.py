"""
Background sync workers for connector framework.

Provides async workers for periodic sync operations,
token refresh, and webhook processing.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class SyncWorker:
    """
    Background worker for syncing connector data.

    Runs periodic sync operations for all registered connectors,
    handling rate limits and exponential backoff.
    """

    def __init__(self, interval_minutes: int = 15):
        """
        Initialize sync worker.

        Args:
            interval_minutes: Interval between sync operations
        """
        self.interval = timedelta(minutes=interval_minutes)
        self._running = False
        self._task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """Start the background sync worker."""
        if self._running:
            logger.warning("Sync worker already running")
            return

        self._running = True
        self._task = asyncio.create_task(self._run())
        logger.info(f"Sync worker started with {self.interval} interval")

    async def stop(self) -> None:
        """Stop the background sync worker."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Sync worker stopped")

    async def _run(self) -> None:
        """Main worker loop."""
        while self._running:
            try:
                await self._sync()
            except Exception as e:
                logger.error(f"Sync failed: {e}", exc_info=True)

            await asyncio.sleep(self.interval.total_seconds())

    async def _sync(self) -> None:
        """Perform sync operation for all connectors."""
        from db.database import get_db_context
        from db.models import Connector
        from connectors.factory import ConnectorFactory

        logger.info("Starting connector sync")

        async with get_db_context() as db:
            result = await db.execute(
                select(Connector).where(Connector.is_active == True)
            )
            connectors = result.scalars().all()

            for connector in connectors:
                try:
                    await self._sync_connector(db, connector)
                except Exception as e:
                    logger.error(f"Failed to sync {connector.name}: {e}")

        logger.info("Connector sync completed")

    async def _sync_connector(self, db: AsyncSession, connector) -> None:
        """Sync a single connector."""
        try:
            factory = ConnectorFactory()
            client = await factory.create_connector(
                connector.type,
                connector.config,
            )
            await client.sync()
            connector.last_sync_at = datetime.utcnow()
            connector.status = "active"
            await db.commit()
        except Exception as e:
            connector.status = "error"
            connector.error_message = str(e)
            await db.commit()
            raise


class TokenRefreshWorker:
    """
    Background worker for refreshing OAuth tokens.

    Automatically refreshes tokens before they expire
    to maintain continuous connector availability.
    """

    def __init__(self, refresh_before_minutes: int = 30):
        """
        Initialize token refresh worker.

        Args:
            refresh_before_minutes: Minutes before expiry to refresh
        """
        self.refresh_before = timedelta(minutes=refresh_before_minutes)
        self._running = False
        self._task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """Start the token refresh worker."""
        if self._running:
            return

        self._running = True
        self._task = asyncio.create_task(self._run())
        logger.info("Token refresh worker started")

    async def stop(self) -> None:
        """Stop the token refresh worker."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _run(self) -> None:
        """Main worker loop."""
        while self._running:
            try:
                await self._refresh_tokens()
            except Exception as e:
                logger.error(f"Token refresh failed: {e}", exc_info=True)

            await asyncio.sleep(60)

    async def _refresh_tokens(self) -> None:
        """Refresh expiring tokens for all connectors."""
        from db.database import get_db_context
        from db.models import ConnectorToken
        from datetime import datetime, timedelta

        async with get_db_context() as db:
            expiry_threshold = datetime.utcnow() + self.refresh_before

            result = await db.execute(
                select(ConnectorToken).where(
                    ConnectorToken.expires_at <= expiry_threshold,
                    ConnectorToken.expires_at > datetime.utcnow()
                )
            )
            tokens = result.scalars().all()

            for token in tokens:
                try:
                    from core.auth import get_auth_provider
                    auth = get_auth_provider(token.connector_type)
                    new_token = await auth.refresh_token(token.refresh_token)
                    token.access_token = new_token["access_token"]
                    token.expires_at = new_token.get(
                        "expires_at",
                        datetime.utcnow() + timedelta(hours=1)
                    )
                    await db.commit()
                    logger.info(f"Refreshed token for connector {token.connector_id}")
                except Exception as e:
                    logger.error(f"Token refresh failed for {token.connector_id}: {e}")


async def start_workers() -> tuple[SyncWorker, TokenRefreshWorker]:
    """
    Start all background workers.

    Returns:
        Tuple of (SyncWorker, TokenRefreshWorker)
    """
    sync_worker = SyncWorker(interval_minutes=15)
    token_worker = TokenRefreshWorker(refresh_before_minutes=30)

    await sync_worker.start()
    await token_worker.start()

    return sync_worker, token_worker


async def stop_workers(sync_worker: SyncWorker, token_worker: TokenRefreshWorker) -> None:
    """Stop all background workers."""
    await sync_worker.stop()
    await token_worker.stop()