"""Find stored files that no dataset version points to: ``python -m app.cleanup``.

They remain when a server stops between writing a file and saving its record, or
between erasing a record and its file. Nothing is deleted without ``--delete``,
and folders younger than a day are left alone because an upload may be running.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from sqlalchemy import select

from . import storage
from .db import session_factory
from .models import DatasetVersion

MIN_AGE_SECONDS = 24 * 3600


def orphans(min_age: float = MIN_AGE_SECONDS) -> list[Path]:
    root = storage.root()
    with session_factory()() as session:
        known = set(session.scalars(select(DatasetVersion.storage_key)))
    limit = time.time() - min_age
    return sorted(
        folder
        for folder in root.glob("*/*")
        if folder.is_dir() and str(folder.relative_to(root)) not in known and folder.stat().st_mtime < limit
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="List stored files that no dataset version points to.")
    parser.add_argument("--delete", action="store_true", help="delete them")
    args = parser.parse_args(argv)
    found = orphans()
    for folder in found:
        print(folder)
        if args.delete:
            storage.remove(folder)
    print(f"{len(found)} folders {'deleted' if args.delete else 'found'}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
