"""Application settings, read from environment variables (and an optional .env file)."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str
    ai_model: str
    ai_timeout: float
    db_path: Path
    host: str
    port: int
    frontend_dir: Path


def get_settings() -> Settings:
    db_path = Path(os.getenv("DB_PATH", "data/workflowai.db"))
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path
    return Settings(
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
        ai_model=os.getenv("AI_MODEL", "claude-sonnet-5-5").strip() or "claude-sonnet-5-5",
        ai_timeout=float(os.getenv("AI_TIMEOUT_SECONDS", "30")),
        db_path=db_path,
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        frontend_dir=BASE_DIR / "frontend",
    )