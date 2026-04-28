import asyncio
import logging
from typing import Dict, Any, Callable, Optional
from datetime import datetime
import json

logger = logging.getLogger(__name__)


class Task:
    def __init__(self, task_id: str, task_type: str, payload: Dict[str, Any]):
        self.id = task_id
        self.type = task_type
        self.payload = payload
        self.created_at = datetime.utcnow()
        self.status = "pending"
        self.result: Optional[Any] = None
        self.error: Optional[str] = None


class TaskQueue:
    def __init__(self, max_size: int = 1000):
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=max_size)
        self.tasks: Dict[str, Task] = {}
        self.running = False

    async def enqueue(self, task_type: str, payload: Dict[str, Any]) -> str:
        task_id = f"{task_type}_{datetime.utcnow().timestamp()}"
        task = Task(task_id, task_type, payload)
        self.tasks[task_id] = task
        await self.queue.put(task)
        logger.info(f"Enqueued task {task_id}")
        return task_id

    async def process_next(self) -> Optional[Task]:
        try:
            task = await asyncio.wait_for(self.queue.get(), timeout=1.0)
        except asyncio.TimeoutError:
            return None

        logger.info(f"Processing task {task.id}")
        task.status = "running"

        try:
            result = await self._execute_task(task)
            task.result = result
            task.status = "completed"
            logger.info(f"Task {task.id} completed")
        except Exception as e:
            task.error = str(e)
            task.status = "failed"
            logger.error(f"Task {task.id} failed: {e}")

        return task

    async def _execute_task(self, task: Task) -> Any:
        handlers = {
            "sync": process_sync_task,
            "webhook": process_webhook_task,
            "refresh_token": process_refresh_token_task,
        }

        handler = handlers.get(task.type)
        if not handler:
            raise ValueError(f"Unknown task type: {task.type}")

        return await handler(task.payload)

    async def process_all(self) -> list[Task]:
        processed = []
        while not self.queue.empty():
            task = await self.process_next()
            if task:
                processed.append(task)
        return processed

    async def get_task_status(self, task_id: str) -> Optional[Task]:
        return self.tasks.get(task_id)


async def process_sync_task(payload: Dict[str, Any]) -> Dict[str, Any]:
    from .sync import SyncWorker

    provider = payload.get("provider")
    user_id = payload.get("user_id")

    worker = SyncWorker()

    if user_id:
        await worker.sync_user(user_id, provider)
    else:
        await worker.sync_provider(provider)

    return {"status": "synced", "provider": provider}


async def process_webhook_task(payload: Dict[str, Any]) -> Dict[str, Any]:
    from ..models.webhooks import WebhookEvent, WebhookProcessor

    provider = payload.get("provider")
    event_data = payload.get("event_data", {})

    event = WebhookEvent(
        id=f"{provider}_{datetime.utcnow().timestamp()}",
        provider=provider,
        event_type=event_data.get("type", "unknown"),
        payload=event_data,
        received_at=datetime.utcnow(),
    )

    processor = WebhookProcessor()
    await processor.enqueue(event)
    processed = await processor.process_next()

    return {"status": "processed", "event_id": event.id}


async def process_refresh_token_task(payload: Dict[str, Any]) -> Dict[str, Any]:
    from ..auth.tokens import TokenStore

    user_id = payload.get("user_id")
    provider = payload.get("provider")

    store = TokenStore()
    new_token = await store.refresh_token_if_needed(user_id, provider)

    return {"status": "refreshed" if new_token else "not_needed", "provider": provider}