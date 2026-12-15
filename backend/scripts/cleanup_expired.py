"""Report or remove expired sessions, dead email tokens and ended rate-limit windows.

Dry run by default — it only counts:

    python scripts/cleanup_expired.py

Remove them (users and workspace data are never touched):

    python scripts/cleanup_expired.py --apply

Uses DATABASE_URL from the environment / backend/.env, like the API. Suitable
for a daily scheduled job in production; the API also purges opportunistically
after sign-ins.
"""

import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.session import AsyncSessionLocal, ensure_schema  # noqa: E402
from services.session_cleanup import purge_expired  # noqa: E402


async def main(apply: bool) -> None:
    await ensure_schema()
    async with AsyncSessionLocal() as db:
        counts = await purge_expired(db, dry_run=not apply)
        if apply:
            await db.commit()
    mode = "removed" if apply else "would remove (dry run)"
    for name, count in counts.items():
        print(f"{name}: {count} {mode}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="delete the rows instead of only counting them")
    asyncio.run(main(parser.parse_args().apply))
