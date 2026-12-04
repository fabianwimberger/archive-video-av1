"""Configuration management for the conversion service."""

import os
import socket
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
ASSET_ROOT = APP_ROOT if (APP_ROOT / "frontend").is_dir() else APP_ROOT.parent

# Only this prefix of the wrapper's work directories is ours to delete.
CONVERSION_WORK_PREFIX = "conversion."


def _env_bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    SOURCE_MOUNT: str = os.getenv("SOURCE_MOUNT", "/videos")
    TEMP_DIR: str = os.getenv("TEMP_DIR", "/app/temp")
    DATABASE_PATH: str = os.getenv("DATABASE_PATH", "/app/data/app.db")

    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    @property
    def DATABASE_URL(self) -> str:
        return f"sqlite+aiosqlite:///{self.DATABASE_PATH}"

    CONVERSION_WRAPPER_SCRIPT: str = str(
        ASSET_ROOT / "scripts" / "conversion_wrapper.sh"
    )

    JOB_HISTORY_RETENTION_DAYS: int = int(os.getenv("JOB_HISTORY_RETENTION_DAYS", "0"))
    JOB_HISTORY_MAX_ROWS: int = int(os.getenv("JOB_HISTORY_MAX_ROWS", "0"))

    DISTRIBUTED_ENABLED: bool = _env_bool("DISTRIBUTED_ENABLED")
    DISTRIBUTED_NODE_ID: str = os.getenv("DISTRIBUTED_NODE_ID", socket.gethostname())
    DISTRIBUTED_NODE_NAME: str = os.getenv("DISTRIBUTED_NODE_NAME", DISTRIBUTED_NODE_ID)
    DISTRIBUTED_PUBLIC_URL: str = os.getenv("DISTRIBUTED_PUBLIC_URL", "")
    DISTRIBUTED_LEADER_URL: str = os.getenv("DISTRIBUTED_LEADER_URL", "")
    DISTRIBUTED_PEERS: list[str] = [
        peer.strip().rstrip("/")
        for peer in os.getenv("DISTRIBUTED_PEERS", "").split(",")
        if peer.strip()
    ]
    DISTRIBUTED_DISCOVERY_GROUP: str = os.getenv(
        "DISTRIBUTED_DISCOVERY_GROUP", "239.255.42.99"
    )
    DISTRIBUTED_DISCOVERY_PORT: int = int(
        os.getenv("DISTRIBUTED_DISCOVERY_PORT", "9988")
    )
    DISTRIBUTED_HEARTBEAT_SECONDS: float = float(
        os.getenv("DISTRIBUTED_HEARTBEAT_SECONDS", "5")
    )
    DISTRIBUTED_PROGRESS_SECONDS: float = float(
        os.getenv("DISTRIBUTED_PROGRESS_SECONDS", "1")
    )
    DISTRIBUTED_PEER_TTL_SECONDS: float = float(
        os.getenv("DISTRIBUTED_PEER_TTL_SECONDS", "20")
    )
    DISTRIBUTED_WORKER_TIMEOUT_SECONDS: float = float(
        os.getenv("DISTRIBUTED_WORKER_TIMEOUT_SECONDS", "120")
    )
    DISTRIBUTED_MAX_REQUEUES: int = int(os.getenv("DISTRIBUTED_MAX_REQUEUES", "3"))
    # Must be the same shared storage on every node; defaults inside SOURCE_MOUNT.
    DISTRIBUTED_STATE_DIR: str = os.getenv("DISTRIBUTED_STATE_DIR", "")

    CORS_ORIGINS: list = os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",")

    def clean_temp_dir(self) -> None:
        """Remove conversion work directories left behind by interrupted runs.

        TEMP_DIR is operator-configurable, so only entries the wrapper creates
        are removed, and a path that overlaps the source mount is refused.
        """
        import logging
        import shutil

        logger = logging.getLogger(__name__)
        temp_path = Path(self.TEMP_DIR).resolve()
        source_path = Path(self.SOURCE_MOUNT).resolve()

        overlaps_source = (
            temp_path == source_path
            or temp_path.is_relative_to(source_path)
            or source_path.is_relative_to(temp_path)
        )
        if overlaps_source:
            logger.error(
                "Not cleaning TEMP_DIR %s: it overlaps SOURCE_MOUNT %s",
                temp_path,
                source_path,
            )
            return

        if not temp_path.is_dir():
            return

        for item in temp_path.iterdir():
            if item.is_symlink() or not item.is_dir():
                continue
            if not item.name.startswith(CONVERSION_WORK_PREFIX):
                continue
            shutil.rmtree(item, ignore_errors=True)
            logger.info("Removed orphaned conversion directory: %s", item.name)

    def ensure_directories(self):
        """Ensure required directories exist and clean temp directory."""
        import logging

        logger = logging.getLogger(__name__)

        # Files left by an interrupted run are never reused.
        temp_path = Path(self.TEMP_DIR)
        if temp_path.exists():
            self.clean_temp_dir()
            logger.info("Temp directory cleaned on startup")

        temp_path.mkdir(parents=True, exist_ok=True)
        Path(self.DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
