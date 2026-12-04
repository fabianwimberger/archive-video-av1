"""Lifecycle helpers for startup/shutdown."""

import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path
from sqlalchemy import and_, delete, func, or_, select, update
from app.database import AsyncSessionLocal
from app.models.preset import Preset
from app.models.conversion_record import ConversionRecord
from app.models.job import Job
from app.config import settings
from app.services.settings_service import settings_service

logger = logging.getLogger(__name__)

# The leader requeues remote jobs whose error starts with this prefix.
INTERRUPTED_ERROR_PREFIX = "Interrupted by"

BASE_SVT_PARAMS = (
    "tune=1:enable-variance-boost=1:tf-strength=1:sharpness=1:enable-restoration=1"
    ":enable-qm=1:qm-min=0:qm-max=15:chroma-qm-min=8:chroma-qm-max=15"
)

# No variance-boost/tf-strength: not worth their bitrate cost on animated content.
ANIMATED_SVT_PARAMS = (
    "tune=1:sharpness=1:enable-restoration=1"
    ":enable-qm=1:qm-min=0:qm-max=15:chroma-qm-min=8:chroma-qm-max=15"
)

BUILTIN_PRESETS = [
    {
        "name": "Default",
        "description": "General purpose preset",
        "is_builtin": True,
        "crf": 26,
        "encoder_preset": 4,
        "svt_params": BASE_SVT_PARAMS,
        "audio_bitrate": "96k",
        "skip_crop_detect": False,
        "max_resolution": 1080,
    },
    {
        "name": "Animated",
        "description": "Optimized for animated content",
        "is_builtin": True,
        "crf": 35,
        "encoder_preset": 4,
        "svt_params": ANIMATED_SVT_PARAMS,
        "audio_bitrate": "96k",
        "skip_crop_detect": False,
        "max_resolution": 1080,
    },
    {
        "name": "Grainy",
        "description": "Optimized for grainy film content",
        "is_builtin": True,
        "crf": 26,
        "encoder_preset": 4,
        "svt_params": f"{BASE_SVT_PARAMS}:film-grain=12:film-grain-denoise=1",
        "audio_bitrate": "96k",
        "skip_crop_detect": False,
        "max_resolution": 1080,
    },
    {
        "name": "Very Grainy",
        "description": "Optimized for heavily grainy film content",
        "is_builtin": True,
        "crf": 26,
        "encoder_preset": 4,
        "svt_params": f"{BASE_SVT_PARAMS}:film-grain=18:film-grain-denoise=1",
        "audio_bitrate": "96k",
        "skip_crop_detect": False,
        "max_resolution": 1080,
    },
]


async def sync_builtin_presets():
    """Sync built-in presets to ensure they match code defaults."""
    async with AsyncSessionLocal() as db:
        for builtin in BUILTIN_PRESETS:
            result = await db.execute(
                select(Preset).where(Preset.name == builtin["name"])
            )
            preset = result.scalar_one_or_none()
            if preset is None:
                preset = Preset(**builtin)
                db.add(preset)
                logger.info(f"Created built-in preset: {builtin['name']}")
            elif preset.is_builtin:
                preset.crf = builtin["crf"]
                preset.encoder_preset = builtin["encoder_preset"]
                preset.svt_params = builtin["svt_params"]
                preset.audio_bitrate = builtin["audio_bitrate"]
                preset.skip_crop_detect = builtin["skip_crop_detect"]
                preset.max_resolution = builtin["max_resolution"]
                preset.description = builtin["description"]
                logger.info(f"Synced built-in preset: {builtin['name']}")
        await db.commit()


async def recover_interrupted_jobs():
    """Mark jobs this node was running as failed due to restart."""
    interrupted = Job.status == "processing"
    if settings.DISTRIBUTED_ENABLED:
        # Work delegated to this node may already have been requeued by the
        # leader, so it must not start before the leader confirms it.
        interrupted = or_(
            interrupted,
            and_(
                Job.status == "pending",
                Job.assigned_worker_id == settings.DISTRIBUTED_NODE_ID,
            ),
        )

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            update(Job)
            .where(
                interrupted,
                Job.remote_job_id.is_(None),
                Job.assigned_worker_url.is_(None),
            )
            .values(
                status="failed",
                error_message=f"{INTERRUPTED_ERROR_PREFIX} service restart",
                completed_at=datetime.now(timezone.utc),
            )
        )
        if result.rowcount:
            logger.info(f"Marked {result.rowcount} interrupted job(s) as failed")
        await db.commit()


async def prune_history():
    """Prune old finished jobs based on retention settings."""
    values = await settings_service.get_all()
    retention_days = values["JOB_HISTORY_RETENTION_DAYS"]["value"]
    max_rows = values["JOB_HISTORY_MAX_ROWS"]["value"]

    if retention_days <= 0 and max_rows <= 0:
        return

    async with AsyncSessionLocal() as db:
        deleted_total = 0

        if retention_days > 0:
            cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
            result = await db.execute(
                delete(Job).where(
                    Job.status.in_(["completed", "failed", "cancelled"]),
                    Job.completed_at < cutoff,
                )
            )
            deleted_total += result.rowcount

        if max_rows > 0:
            count_result = await db.execute(
                select(func.count()).select_from(
                    select(Job)
                    .where(Job.status.in_(["completed", "failed", "cancelled"]))
                    .subquery()
                )
            )
            finished_count = count_result.scalar() or 0

            excess = finished_count - max_rows
            if excess > 0:
                subq = (
                    select(Job.id)
                    .where(Job.status.in_(["completed", "failed", "cancelled"]))
                    .order_by(Job.completed_at.asc())
                    .limit(excess)
                    .subquery()
                )
                result = await db.execute(
                    delete(Job).where(Job.id.in_(select(subq.c.id)))
                )
                deleted_total += result.rowcount

        if deleted_total > 0:
            logger.info(f"Pruned {deleted_total} finished job(s) from history")

        await db.commit()


async def prune_missing_conversion_records() -> None:
    """Drop evidence whose output disappeared outside the API or after a crash."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(ConversionRecord))
        stale = [
            record
            for record in result.scalars().all()
            if not Path(record.output_file).exists()
        ]
        for record in stale:
            await db.delete(record)
        if stale:
            logger.info("Removed %s conversion record(s) without an output", len(stale))
        await db.commit()
