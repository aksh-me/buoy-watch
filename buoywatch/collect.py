"""Checks every buoy for new readings and stores them.

python -m buoywatch.collect              one round
python -m buoywatch.collect --every 30   a round every 30 minutes
"""

import argparse
import logging
import os
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
import psycopg

from buoywatch import store
from buoywatch.models import BUOYS, Buoy
from buoywatch.source import SourceError, fetch

log = logging.getLogger(__name__)

FIRST_LOAD = timedelta(days=365)
# Wider than needed: the server's record of its newest reading can be hours behind,
# and asking only for what comes after it can wrongly return nothing.
LOOK_BACK = timedelta(hours=48)


def start_time(latest: datetime | None, now: datetime) -> datetime:
    """Where to start reading from. After a long outage this covers the whole gap."""
    if latest is None:
        return now - FIRST_LOAD
    return min(latest, now - LOOK_BACK)


def collect_all(conn: psycopg.Connection, client: httpx.Client, now: datetime) -> bool:
    """One round. False only if every buoy failed, so one bad answer isn't an alarm."""
    results = [_collect(conn, client, buoy, now) for buoy in BUOYS]
    return any(results)


def _collect(
    conn: psycopg.Connection, client: httpx.Client, buoy: Buoy, now: datetime
) -> bool:
    began = time.monotonic()

    def finished() -> datetime:
        return now + timedelta(seconds=time.monotonic() - began)

    try:
        since = start_time(store.latest_at(conn, buoy.id), now)
        fetched = fetch(client, buoy.dataset, since, now)
        # Together or not at all: a check is never recorded without its readings.
        with conn.transaction():
            store.save_readings(conn, buoy.id, fetched.readings)
            store.record_run(
                conn, buoy.id, now, finished(), True, fetched.rows, fetched.rejected, None
            )
    except SourceError as error:
        problem = str(error)
        log.error("%s: %s", buoy.id, problem)
    except psycopg.Error as error:
        problem = _database_problem(error)
        log.error("%s: %s", buoy.id, problem)
    except Exception as error:
        problem = f"unexpected {type(error).__name__}"
        log.exception("%s: %s", buoy.id, problem)
    else:
        log.info("%s: %d rows, %d rejected", buoy.id, fetched.rows, fetched.rejected)
        return True
    store.record_run(conn, buoy.id, now, finished(), False, 0, 0, problem)
    return False


def run_once(url: str) -> bool:
    try:
        with store.connect(url) as conn, httpx.Client() as client:
            store.ensure_schema(conn)
            return collect_all(conn, client, datetime.now(UTC))
    except psycopg.Error as error:
        log.error(_database_problem(error))
        return False


def _database_problem(error: psycopg.Error) -> str:
    # Only the kind of error: the full message can contain the database's address.
    return f"database problem ({type(error).__name__})"


def main(argv: list[str] | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
    parser = argparse.ArgumentParser(description="Check every buoy for new readings.")
    parser.add_argument("--every", type=int, metavar="MINUTES", help="keep going, at this pace")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Set DATABASE_URL to the address of the database. See .env.example.")

    while True:
        worked = run_once(url)
        if args.every is None:
            sys.exit(0 if worked else 1)
        sleep(args.every * 60)


if __name__ == "__main__":
    main()
