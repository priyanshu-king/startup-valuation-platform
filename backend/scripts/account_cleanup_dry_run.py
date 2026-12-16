"""Dry run: list every record that deleting ONE account would remove.

READ-ONLY. This script contains no delete, update or insert statements. It
opens the database, runs SELECT queries inside a transaction that is always
rolled back, and prints what *would* be removed, grouped by table, plus safety
checks. Actual deletion is deliberately not implemented: it needs explicit
approval of this output first.

Usage (from the ``backend`` folder):

    python scripts/account_cleanup_dry_run.py --email qa.test.1797086273@example.com
    python scripts/account_cleanup_dry_run.py --email ... --database-url sqlite:///data/startup_valuation.db
    python scripts/account_cleanup_dry_run.py --email ... --json report.json

Without --database-url the app's configured DATABASE_URL is used. Passwords,
password hashes and session tokens are never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, inspect, text  # noqa: E402

# Columns that identify a row in the listing. Secrets are never selected.
LABEL_COLUMNS = ("name", "title", "display_name", "item_key", "kind", "status", "note", "company_name",
                 "startup_name", "method", "valuation_base", "overall_score", "created_at")
NEVER_PRINT = {"password_hash", "token_hash", "token", "csrf_token", "inputs_json", "results_json",
               "content_json", "assumptions_json", "sections_json", "pdf_bytes", "notes"}
OWNER_COLUMNS = ("owner_id", "user_id")


def sync_url(url: str) -> str:
    """The app uses async drivers; this read-only check uses the sync ones."""
    return (url.replace("sqlite+aiosqlite", "sqlite").replace("postgresql+asyncpg", "postgresql")
            .replace("postgres://", "postgresql://"))


def configured_url() -> str:
    from core.config import settings  # noqa: PLC0415
    return settings.DATABASE_URL


def dry_run(database_url: str, email: str) -> dict[str, Any]:
    engine = create_engine(sync_url(database_url))
    report: dict[str, Any] = {"email": email, "database": engine.url.render_as_string(hide_password=True),
                              "tables": {}, "total_records": 0, "safety": {}, "read_only": True}
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            user = conn.execute(text("SELECT id, email, display_name, created_at FROM users WHERE lower(email) = lower(:e)"),
                                {"e": email}).mappings().first()
            if user is None:
                report["error"] = "No account with this email address. Nothing would be deleted."
                return report
            uid = user["id"]
            report["account"] = {"id": uid, "email": user["email"], "display_name": user["display_name"],
                                 "created_at": str(user["created_at"])}
            inspector = inspect(conn)
            company_ids: list[int] = []
            for table in sorted(inspector.get_table_names()):
                if table == "alembic_version":
                    continue
                columns = [c["name"] for c in inspector.get_columns(table)]
                owner_col = next((c for c in OWNER_COLUMNS if c in columns), None)
                if table == "users":
                    where, params = "id = :uid", {"uid": uid}
                elif owner_col:
                    where, params = f'"{owner_col}" = :uid', {"uid": uid}
                else:
                    continue
                shown = [c for c in ("id", *LABEL_COLUMNS, "company_id") if c in columns and c not in NEVER_PRINT]
                cols = ", ".join(f'"{c}"' for c in dict.fromkeys(shown))
                order = "id" if "id" in columns else ("created_at" if "created_at" in columns else "1")
                rows = [dict(r) for r in conn.execute(text(f'SELECT {cols} FROM "{table}" WHERE {where} ORDER BY {order}'), params).mappings()]
                if table == "companies":
                    company_ids = [r["id"] for r in rows]
                if rows:
                    report["tables"][table] = {"count": len(rows), "records": [{k: (str(v) if v is not None else None)
                                                                                for k, v in r.items()} for r in rows]}
                    report["total_records"] += len(rows)

            # Safety checks: nothing belonging to another account may be touched.
            others: dict[str, int] = {}
            if company_ids:
                marks = ", ".join(str(int(c)) for c in company_ids)
                for table in inspector.get_table_names():
                    columns = [c["name"] for c in inspector.get_columns(table)]
                    owner_col = next((c for c in OWNER_COLUMNS if c in columns), None)
                    if "company_id" in columns and owner_col:
                        n = conn.execute(text(f'SELECT count(*) FROM "{table}" WHERE company_id IN ({marks}) '
                                              f'AND ("{owner_col}" IS NULL OR "{owner_col}" != :uid)'), {"uid": uid}).scalar()
                        if n:
                            others[table] = n
            report["safety"]["other_accounts_rows_linked_to_these_startups"] = others
            report["safety"]["other_accounts"] = conn.execute(text("SELECT count(*) FROM users WHERE id != :uid"), {"uid": uid}).scalar()
            report["safety"]["ownerless_rows_left_untouched"] = {
                t: conn.execute(text(f'SELECT count(*) FROM "{t}" WHERE owner_id IS NULL')).scalar()
                for t in ("startup_profiles", "valuation_results") if t in inspector.get_table_names()}
        finally:
            trans.rollback()      # read-only: nothing is ever committed
    engine.dispose()
    return report


def print_report(report: dict[str, Any]) -> None:
    print("DRY RUN — nothing has been deleted or changed.")
    print(f"Database: {report['database']}")
    if "error" in report:
        print(report["error"])
        return
    a = report["account"]
    print(f"Account:  #{a['id']} {a['email']} ({a['display_name']}), created {a['created_at']}\n")
    print(f"Records that deleting this account would remove: {report['total_records']}\n")
    for table, info in report["tables"].items():
        print(f"── {table} ({info['count']})")
        for record in info["records"]:
            print("   " + ", ".join(f"{k}={v}" for k, v in record.items() if v not in (None, "")))
        print()
    s = report["safety"]
    print("Safety checks")
    print(f"  Other accounts in the database (not touched): {s['other_accounts']}")
    linked = s["other_accounts_rows_linked_to_these_startups"]
    print(f"  Other accounts' rows linked to this account's startups: {sum(linked.values())}"
          + (f" {linked}  ← STOP: review before any deletion" if linked else " (none)"))
    print(f"  Ownerless legacy rows (not touched): {s['ownerless_rows_left_untouched']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only dry run of deleting one account.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--database-url", default=None, help="Defaults to the app's DATABASE_URL.")
    parser.add_argument("--json", default=None, help="Also write the report to this JSON file.")
    args = parser.parse_args()
    # The report contains non-ASCII characters (dashes, box lines, names). On Windows, output
    # redirected to a file or pipe defaults to the ANSI code page and printing would fail, so
    # always write UTF-8. Changes nothing else about the report.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    report = dry_run(args.database_url or configured_url(), args.email)
    print_report(report)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)


if __name__ == "__main__":
    main()
