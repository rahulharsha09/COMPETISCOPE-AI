"""Add manual/automatic provenance to SQLite intelligence events.

Run from ``backend`` with ``python -m migrations.add_event_collection_method``.
The additive migration preserves existing events and is safe to rerun.
"""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app.config import DATABASE_URL


def migrate(engine: Engine) -> bool:
    if engine.dialect.name != "sqlite":
        raise RuntimeError("The event collection-method migration supports SQLite only")

    with engine.begin() as connection:
        tables = set(connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).scalars())
        if "events" not in tables:
            raise RuntimeError("The events table does not exist; initialize the application schema first")

        columns = {
            row[1] for row in connection.exec_driver_sql("PRAGMA table_info('events')").all()
        }
        if "collection_method" in columns:
            return False

        connection.exec_driver_sql(
            "ALTER TABLE events ADD COLUMN collection_method VARCHAR(40) NOT NULL DEFAULT 'automatic'"
        )
        return True


def main() -> None:
    engine = create_engine(DATABASE_URL)
    try:
        print({"event_collection_method_column_added": migrate(engine)})
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
