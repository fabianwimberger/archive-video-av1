"""Evidence of finished conversions, shared by workers and the leader."""

from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversion_record import ConversionRecord


async def record_conversion(
    db: AsyncSession,
    *,
    source_file: str,
    output_file: str,
    source_size_bytes: Optional[int],
    output_size_bytes: Optional[int],
    completed_at: Optional[datetime],
) -> None:
    """Upsert the deletion evidence for an output.

    Sizes may be unknown; the source guard then stays closed while the output
    itself remains deletable.
    """
    result = await db.execute(
        select(ConversionRecord)
        .where(ConversionRecord.output_file == output_file)
        .limit(1)
    )
    record = result.scalar_one_or_none()
    if record is None:
        db.add(
            ConversionRecord(
                source_file=source_file,
                output_file=output_file,
                source_size_bytes=source_size_bytes,
                output_size_bytes=output_size_bytes,
                completed_at=completed_at,
            )
        )
        return

    record.source_file = source_file  # type: ignore[assignment]
    record.source_size_bytes = source_size_bytes  # type: ignore[assignment]
    record.output_size_bytes = output_size_bytes  # type: ignore[assignment]
    record.completed_at = completed_at  # type: ignore[assignment]
