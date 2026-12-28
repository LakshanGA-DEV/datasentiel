"""permanent deletion, and how a file was read

Completed analyses and stored versions stay protected. They can only be deleted
as part of an erasure, which has to say so inside its own transaction with
``SET LOCAL datasentinel.erase = 'on'``. The audit log keeps a record of it.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

_ERASING = "TG_OP = 'DELETE' AND current_setting('datasentinel.erase', true) = 'on'"


def _analyses(allow: str) -> str:
    return f"""
CREATE OR REPLACE FUNCTION protect_completed_analysis() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  {allow}
  IF OLD.status = 'completed' THEN
    RAISE EXCEPTION 'analysis % is completed and cannot be changed', OLD.id USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;
"""


def _versions(allow: str, extra: str) -> str:
    new, old = (f", {side}.{extra}" if extra else "" for side in ("NEW", "OLD"))
    return f"""
CREATE OR REPLACE FUNCTION protect_version_content() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  {allow}
  IF TG_OP = 'DELETE' OR
     (NEW.sha256, NEW.schema_fingerprint, NEW.number, NEW.dataset_id, NEW.storage_key, NEW.ingest{new})
     IS DISTINCT FROM
     (OLD.sha256, OLD.schema_fingerprint, OLD.number, OLD.dataset_id, OLD.storage_key, OLD.ingest{old}) THEN
    RAISE EXCEPTION 'dataset version % cannot be changed', OLD.id USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END $$;
"""


def upgrade() -> None:
    op.add_column("dataset_versions", sa.Column("reading_key", sa.String(length=40), nullable=True))
    # What version 1.0 stored about each file, written the way new uploads write it.
    op.execute(
        """
        UPDATE dataset_versions SET reading_key = CASE WHEN file_format = 'parquet' THEN 'parquet' ELSE
          replace(coalesce(ingest->>'encoding', 'utf-8'), 'utf-8-sig', 'utf-8') || '|' || coalesce(ingest->>'delimiter', ',')
        END
        """
    )
    op.alter_column("dataset_versions", "reading_key", nullable=False)
    op.drop_constraint(op.f("uq_dataset_versions_dataset_id_sha256"), "dataset_versions", type_="unique")
    op.create_unique_constraint(
        op.f("uq_dataset_versions_dataset_id_sha256_reading_key"),
        "dataset_versions",
        ["dataset_id", "sha256", "reading_key"],
    )
    allow = f"IF {_ERASING} THEN RETURN OLD; END IF;"
    op.execute(_analyses(allow))
    op.execute(_versions(allow, "reading_key"))


def downgrade() -> None:
    op.execute(_analyses(""))
    op.execute(_versions("", ""))
    op.drop_constraint(op.f("uq_dataset_versions_dataset_id_sha256_reading_key"), "dataset_versions", type_="unique")
    op.create_unique_constraint(
        op.f("uq_dataset_versions_dataset_id_sha256"), "dataset_versions", ["dataset_id", "sha256"]
    )
    op.drop_column("dataset_versions", "reading_key")
