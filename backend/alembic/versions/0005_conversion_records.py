"""Keep conversion evidence after history pruning

Revision ID: 0005_conversion_records
Revises: 0004_requeue_count
Create Date: 2026-12-03 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op  # type: ignore
import sqlalchemy as sa

revision: str = "0005_conversion_records"
down_revision: Union[str, None] = "0004_requeue_count"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "conversion_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_file", sa.String(), nullable=False),
        sa.Column("output_file", sa.String(), nullable=False),
        sa.Column("source_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("output_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_conversion_records_id", "conversion_records", ["id"])
    op.create_index(
        "ix_conversion_records_output_file", "conversion_records", ["output_file"]
    )
    op.create_index(
        "idx_conversion_records_source", "conversion_records", ["source_file"]
    )
    # Existing outputs must stay deletable: their history may be pruned later.
    op.execute(
        """
        INSERT INTO conversion_records
            (source_file, output_file, source_size_bytes, output_size_bytes,
             completed_at)
        SELECT source_file, output_file, source_size_bytes, output_size_bytes,
               completed_at
        FROM jobs
        WHERE status = 'completed'
        """
    )


def downgrade() -> None:
    op.drop_index("idx_conversion_records_source", table_name="conversion_records")
    op.drop_index("ix_conversion_records_output_file", table_name="conversion_records")
    op.drop_index("ix_conversion_records_id", table_name="conversion_records")
    op.drop_table("conversion_records")
