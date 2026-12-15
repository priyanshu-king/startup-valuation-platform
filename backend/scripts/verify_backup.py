"""
SQLite backup and restore check (local / single-server deployments).
=====================================================================

    # Take a consistent copy while the API is running, then verify it:
    python scripts/verify_backup.py backup data/startup_valuation.db ../backups/backup-2026-12-14.db

    # Restore drill: check an existing backup without touching it:
    python scripts/verify_backup.py check ../backups/backup-2026-12-14.db

``backup`` uses SQLite's online backup API (the same as ``sqlite3 .backup``), so
it is safe while the API writes. It never modifies the source database and
refuses to overwrite an existing file. Both commands then check the copy:

* ``PRAGMA integrity_check`` is ``ok``;
* every table of the source has the same number of rows in the copy (backup only);
* the application's own models can read every table of a restored copy
  (the copy is opened from a temporary file, so the backup itself is untouched).

Exit code 0 means the backup is usable. PostgreSQL deployments use pg_dump /
pg_restore instead (docs/DEPLOYMENT.md, section 6).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import sqlite3
import sys
import tempfile
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _tables(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def row_counts(path: str) -> dict[str, int]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in _tables(conn)}
    finally:
        conn.close()


def integrity(path: str) -> str:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return conn.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        conn.close()


def take_backup(source: str, target: str) -> None:
    if not os.path.exists(source):
        raise SystemExit(f"Source database not found: {source}")
    if os.path.exists(target):
        raise SystemExit(f"Refusing to overwrite an existing file: {target}")
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


async def _readable_by_app(path: str) -> dict[str, int]:
    """Open a restored copy with the application's models and count each table through SQLAlchemy."""
    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import create_async_engine

    import models  # noqa: F401  (registers every model)
    from models.base import Base

    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    counts: dict[str, int] = {}
    try:
        async with engine.connect() as conn:
            existing = set(await conn.run_sync(lambda c: c.dialect.get_table_names(c)))
            for table in Base.metadata.sorted_tables:
                if table.name in existing:
                    counts[table.name] = (await conn.execute(select(func.count()).select_from(table))).scalar_one()
    finally:
        await engine.dispose()
    return counts


def check(path: str, expected: dict[str, int] | None = None) -> dict[str, Any]:
    report: dict[str, Any] = {"file": path, "bytes": os.path.getsize(path), "integrity": integrity(path)}
    counts = row_counts(path)
    report["tables"] = len(counts)
    report["rows"] = sum(counts.values())
    if expected is not None:
        report["row_count_mismatches"] = {t: (expected.get(t), counts.get(t)) for t in set(expected) | set(counts)
                                          if expected.get(t) != counts.get(t)}
    with tempfile.TemporaryDirectory() as tmp:          # restore drill on a copy
        restored = os.path.join(tmp, "restored.db")
        shutil.copyfile(path, restored)
        app_counts = asyncio.run(_readable_by_app(restored))
    report["app_readable_tables"] = len(app_counts)
    report["app_row_count_mismatches"] = {t: (counts.get(t), n) for t, n in app_counts.items() if counts.get(t) != n}
    report["ok"] = (report["integrity"] == "ok" and not report.get("row_count_mismatches")
                    and not report["app_row_count_mismatches"] and report["app_readable_tables"] > 0)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("backup", help="take an online backup, then verify it")
    b.add_argument("source")
    b.add_argument("target")
    c = sub.add_parser("check", help="verify an existing backup (restore drill on a temporary copy)")
    c.add_argument("backup")
    args = parser.parse_args(argv)
    if args.command == "backup":
        before = row_counts(args.source)
        take_backup(args.source, args.target)
        report = check(args.target, before)
    else:
        report = check(args.backup)
    for key, value in report.items():
        print(f"{key}: {value}")
    print("RESULT:", "backup is usable" if report["ok"] else "BACKUP FAILED VERIFICATION")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
