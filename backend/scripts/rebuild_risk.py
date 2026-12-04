"""Rebuild every account's Redis risk ledger from Postgres (the source of truth).

    uv run python scripts/rebuild_risk.py            all accounts
    uv run python scripts/rebuild_risk.py --account 3

When to use it: after restoring a database backup, after editing data by hand, or if
Redis and Postgres ever disagree. Stop the API and the risk monitor first: a rebuild
overwrites the ledger, so an order reserved while it runs could be forgotten.
(Missing state needs no script: the API and the monitor recreate it on their own.)
"""

from __future__ import annotations

import argparse
import asyncio

from tre.config import get_settings
from tre.logging_config import setup_logging
from tre.wiring import build_services, close_services


async def run(account_id: int | None) -> None:
    services = build_services(get_settings(), pool_size=2)
    try:
        if account_id is None:
            count = await services.reconciler.rebuild_all()
            print(f"rebuilt the risk state of {count} account(s)")
        elif await services.reconciler.rebuild(account_id):
            book = await services.gate.snapshot(account_id)
            print(f"account {account_id}: {book}")
        else:
            print(f"account {account_id} not found")
    finally:
        await close_services(services)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--account", type=int, help="only this account id")
    args = parser.parse_args()
    setup_logging("INFO", json_output=False)
    asyncio.run(run(args.account))


if __name__ == "__main__":
    main()
