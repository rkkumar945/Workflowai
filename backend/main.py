"""FastAPI application entry point."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .database import init_db
from .routes import router
from .services.ai_service import ai_enabled

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("workflowai")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    s = get_settings()
    if ai_enabled():
        log.info("AI mode: ENABLED (model=%s)", s.ai_model)
    else:
        log.info("AI mode: MOCK (set ANTHROPIC_API_KEY in .env to enable the real model)")
    yield


app = FastAPI(title="WorkFlowAI (VyaparFlow AI)", version="1.0.0", lifespan=lifespan)
app.include_router(router)
# Frontend is mounted last so /api/* routes take priority.
app.mount("/", StaticFiles(directory=str(get_settings().frontend_dir), html=True), name="frontend")