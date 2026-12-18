"""Add dedicated publisher metadata to existing SQLite dataset records.

Run from ``backend`` after the application tables exist:
    python -m migrations.add_dataset_publisher

The migration is idempotent and preserves dataset records and import history.
"""

from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.config import DATABASE_URL

OFCOM_Q2_2026_URL = (
    "https://www.ofcom.org.uk/siteassets/resources/documents/research-and-data/"
    "multi-sector/pay-tv-complaints/2026/q2-2026-summary-csv.csv?v=427004"
)


def migrate(engine: Engine) -> dict[str, int | bool]:
    if engine.dialect.name != "sqlite":
        raise RuntimeError("The publisher migration supports SQLite only")

    with engine.begin() as connection:
        table_names = set(connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'").scalars())
        if "datasets" not in table_names:
            raise RuntimeError("The datasets table does not exist; initialize the application schema first")

        columns = {
            row[1]
            for row in connection.exec_driver_sql("PRAGMA table_info('datasets')").all()
        }
        added_column = "publisher" not in columns
        if added_column:
            connection.exec_driver_sql(
                "ALTER TABLE datasets ADD COLUMN publisher VARCHAR(240) NOT NULL DEFAULT ''"
            )

        updated = connection.execute(
            text("""UPDATE datasets SET publisher = 'Ofcom'
                    WHERE publisher = '' AND source_url = :source_url AND version = 'Q2 2026'"""),
            {"source_url": OFCOM_Q2_2026_URL},
        ).rowcount

    return {"publisher_column_added": added_column, "ofcom_rows_backfilled": int(updated or 0)}


def main() -> None:
    engine = create_engine(DATABASE_URL)
    try:
        print(migrate(engine))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
