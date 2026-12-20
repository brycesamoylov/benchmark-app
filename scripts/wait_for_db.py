"""Block until the configured database accepts connections, or time out.

Used by the Docker entrypoint so the API container never starts serving
traffic (or tries to run migrations) before Postgres is actually ready.
"""

import sys
import time

from sqlalchemy.exc import OperationalError

from database.session import engine

MAX_ATTEMPTS = 30
DELAY_SECONDS = 1.0


def wait_for_db() -> None:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with engine.connect():
                print(f"database is ready (attempt {attempt})")
                return
        except OperationalError as exc:
            print(f"database not ready yet (attempt {attempt}/{MAX_ATTEMPTS}): {exc}")
            time.sleep(DELAY_SECONDS)

    print(f"database did not become ready after {MAX_ATTEMPTS} attempts", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    wait_for_db()
