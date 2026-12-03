"""Evidence of a finished conversion, kept apart from prunable history."""

from datetime import datetime, timezone

from sqlalchemy import BigInteger, Column, DateTime, Index, Integer, String

from app.database import Base


class ConversionRecord(Base):
    """A completed conversion, used to guard deleting the original.

    Job history rows are pruned by the retention settings; these records are
    not, because the converted file they describe stays on disk.
    """

    __tablename__ = "conversion_records"

    id = Column(Integer, primary_key=True, index=True)
    source_file = Column(String, nullable=False)
    output_file = Column(String, nullable=False, index=True)
    # Sizes prove the pair; when they are unknown the source guard stays shut
    # but the output can still be deleted.
    source_size_bytes = Column(BigInteger, nullable=True)
    output_size_bytes = Column(BigInteger, nullable=True)
    completed_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (Index("idx_conversion_records_source", "source_file"),)
