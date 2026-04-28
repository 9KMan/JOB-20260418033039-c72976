"""
Task queue workers for connector framework.

Provides task definitions for async job processing
including webhooks, sync tasks, and connector operations.
"""

import asyncio
import logging
from typing import Any, Callable, Coroutine, Optional
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

logger = logging.getLogger(__name__)


class TaskPriority(Enum):
    """Task priority levels."""
    HIGH = 1
    NORMAL = 2
    LOW = 3


@dataclass
class Task:
    """Represents a background task."""
    id: str
    name: str
    handler: Callable[..., Coroutine[Any, Any, None]]
    args: tuple = field(default_factory=tuple)
    kwargs: dict = field(default_factory=dict)
    priority: TaskPriority = TaskPriority.NORMAL
    max_retries: int = 3
    retry_count: int = 0
    created_at: datetime = field(default_factory=datetime.utcnow)
    expires_at: Optional[datetime] = None


class TaskQueue:
    """
    Async task queue with priority support.

    Manages background task execution with retry logic,
    timeout handling, and priority queuing.
    """

    def __init__(self, max_workers: int = 10):
        """
        Initialize task queue.

        Args:
            max_workers: Maximum concurrent task workers
        """
        self.max_workers = max_workers
        self._queue: asyncio.PriorityQueue = asyncio.PriorityQueue()
        self._running = False
        self._workers: list[asyncio.Task] = []
        self._tasks: dict[str, Task] = {}

    async def start(self) -> None:
        """Start the task queue workers."""
        if self._running:
            return

        self._running = True
        for i in range(self.max_workers):
            worker = asyncio.create_task(self._worker(i))
            self._workers.append(worker)
        logger.info(f"Task queue started with {self.max_workers} workers")

    async def stop(self) -> None:
        """Stop all task queue workers."""
        self._running = False

        for worker in self._workers:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass

        self._workers.clear()
        logger.info("Task queue stopped")

    async def enqueue(
        self,
        task_id: str,
        name: str,
        handler: Callable[..., Coroutine[Any, Any, None]],
        *args,
        priority: TaskPriority = TaskPriority.NORMAL,
        max_retries: int = 3,
        expires_at: Optional[datetime] = None,
        **kwargs,
    ) -> None:
        """
        Enqueue a new task.

        Args:
            task_id: Unique task identifier
            name: Task name for logging
            handler: Async function to execute
            *args: Positional arguments for handler
            priority: Task priority (1=highest)
            max_retries: Maximum retry attempts on failure
            expires_at: Optional task expiration time
            **kwargs: Keyword arguments for handler
        """
        task = Task(
            id=task_id,
            name=name,
            handler=handler,
            args=args,
            kwargs=kwargs,
            priority=priority,
            max_retries=max_retries,
            expires_at=expires_at,
        )
        self._tasks[task_id] = task
        await self._queue.put((priority.value, task))
        logger.debug(f"Enqueued task {task_id}: {name}")

    async def _worker(self, worker_id: int) -> None:
        """Worker coroutine that processes tasks."""
        while self._running:
            try:
                priority, task = await asyncio.wait_for(
                    self._queue.get(),
                    timeout=1.0
                )
            except asyncio.TimeoutError:
                continue

            if task.expires_at and datetime.utcnow() > task.expires_at:
                logger.warning(f"Task {task.id} expired, skipping")
                self._tasks.pop(task.id, None)
                continue

            try:
                await task.handler(*task.args, **task.kwargs)
                self._tasks.pop(task.id, None)
                logger.debug(f"Completed task {task.id}")
            except Exception as e:
                task.retry_count += 1
                if task.retry_count < task.max_retries:
                    logger.warning(
                        f"Task {task.id} failed (attempt {task.retry_count}), retrying: {e}"
                    )
                    await asyncio.sleep(2 ** task.retry_count)
                    await self._queue.put((priority, task))
                else:
                    logger.error(f"Task {task.id} failed after {task.max_retries} attempts: {e}")
                    self._tasks.pop(task.id, None)


async def webhook_processor(webhook_data: dict) -> None:
    """
    Process incoming webhook events.

    Args:
        webhook_data: Webhook event payload
    """
    from webhooks.handler import WebhookHandler

    handler = WebhookHandler()
    await handler.process(webhook_data)


async def connector_sync_task(connector_id: str, connector_type: str) -> None:
    """
    Sync connector data.

    Args:
        connector_id: Connector ID to sync
        connector_type: Type of connector
    """
    from connectors.factory import ConnectorFactory

    factory = ConnectorFactory()
    client = await factory.create_connector(connector_type, {})
    await client.sync()


@dataclass
class RateLimitInfo:
    """Rate limit tracking information."""
    calls_made: int = 0
    window_start: datetime = field(default_factory=datetime.utcnow)
    limit: int = 60
    window_seconds: int = 60


async def rate_limited_call(
    func: Callable[..., Coroutine[Any, Any, Any]],
    *args,
    rate_limit: RateLimitInfo,
    **kwargs,
) -> Any:
    """
    Execute a function with rate limiting.

    Args:
        func: Async function to call
        *args: Positional arguments
        rate_limit: Rate limit tracking info
        **kwargs: Keyword arguments

    Returns:
        Function result

    Raises:
        RateLimitError: When rate limit is exceeded
    """
    now = datetime.utcnow()

    if (now - rate_limit.window_start).total_seconds() >= rate_limit.window_seconds:
        rate_limit.calls_made = 0
        rate_limit.window_start = now

    if rate_limit.calls_made >= rate_limit.limit:
        wait_time = rate_limit.window_seconds - (now - rate_limit.window_start).total_seconds()
        if wait_time > 0:
            await asyncio.sleep(wait_time)
            rate_limit.calls_made = 0
            rate_limit.window_start = datetime.utcnow()

    rate_limit.calls_made += 1
    return await func(*args, **kwargs)