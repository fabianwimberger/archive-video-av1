"""Cluster queue on shared storage, so a new leader never starts from a stale DB."""

import asyncio
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)

LEDGER_FILENAME = "queue.json"


def ledger_path() -> Path:
    state_dir = settings.DISTRIBUTED_STATE_DIR.strip() or os.path.join(
        settings.SOURCE_MOUNT, ".archive-video-av1"
    )
    return Path(state_dir) / LEDGER_FILENAME


def _read() -> Optional[dict]:
    try:
        with open(ledger_path(), encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return None


def _write(ledger: dict) -> None:
    path = ledger_path()
    # Nodes reach the share under different uids; any of them may lead next.
    try:
        path.parent.mkdir(parents=True)
        os.chmod(path.parent, 0o777)
    except FileExistsError:
        pass
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        os.fchmod(fd, 0o666)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(ledger, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _create(ledger: dict) -> bool:
    """Publish the ledger only if no other node created it first.

    The file is written beside its destination and linked into place, so a
    crash never leaves a truncated ledger that no node can read.
    """
    path = ledger_path()
    # Nodes reach the share under different uids; any of them may lead next.
    try:
        path.parent.mkdir(parents=True)
        os.chmod(path.parent, 0o777)
    except FileExistsError:
        pass

    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        os.fchmod(fd, 0o666)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(ledger, handle)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp_name, path)
        except FileExistsError:
            return False
        return True
    finally:
        Path(tmp_name).unlink(missing_ok=True)


async def create_ledger(ledger: dict) -> bool:
    """Claim a missing ledger; False when another node got there first."""
    return await asyncio.to_thread(_create, ledger)


async def read_ledger() -> Optional[dict]:
    return await asyncio.to_thread(_read)


async def write_ledger(ledger: dict) -> None:
    await asyncio.to_thread(_write, ledger)
