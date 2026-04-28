from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import asyncio
import logging
from contextlib import asynccontextmanager

from pnconnect.api.routes import router as api_router
from pnconnect.api.health import router as health_router
from pnconnect.api.webhooks import router as webhooks_router
from pnconnect.db.postgres import init_db
from pnconnect.db.mongo import init_mongo, get_mongo_client
from pnconnect.workers.tasks import TaskQueue
from pnconnect.workers.sync import SyncWorker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Perceive Now Connector Service")

    init_db()
    logger.info("PostgreSQL initialized")

    try:
        init_mongo()
        logger.info("MongoDB initialized")
    except Exception as e:
        logger.warning(f"MongoDB initialization skipped: {e}")

    app.state.task_queue = TaskQueue()
    app.state.sync_worker = SyncWorker()

    asyncio.create_task(app.state.sync_worker.start())
    logger.info("Sync worker started")

    yield

    await app.state.sync_worker.stop()
    logger.info("Perceive Now Connector Service stopped")


app = FastAPI(
    title="Perceive Now Connector Service",
    description="Enterprise Connector Integrations for PNOS",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(webhooks_router)
app.include_router(api_router)


@app.get("/")
async def root():
    return {
        "service": "Perceive Now Connector Service",
        "version": "1.0.0",
        "status": "running"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)