from sqlalchemy import create_engine, text

from migrations.add_dataset_publisher import OFCOM_Q2_2026_URL, migrate


def test_publisher_migration_backfills_ofcom_and_preserves_rows_and_history(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql("""CREATE TABLE datasets (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, industry TEXT NOT NULL,
            source_platform TEXT NOT NULL, source_url TEXT NOT NULL,
            license TEXT NOT NULL, version TEXT NOT NULL, record_count INTEGER NOT NULL,
            import_status TEXT NOT NULL)""")
        connection.exec_driver_sql("""CREATE TABLE dataset_imports (
            id INTEGER PRIMARY KEY, dataset_id INTEGER NOT NULL, status TEXT NOT NULL)""")
        connection.execute(text("""INSERT INTO datasets
            (id,name,industry,source_platform,source_url,license,version,record_count,import_status)
            VALUES (1,'Ofcom Q2 2026','Telecommunications','CSV upload',:url,
                    'Unconfirmed','Q2 2026',2446,'completed')"""), {"url": OFCOM_Q2_2026_URL})
        connection.exec_driver_sql("INSERT INTO datasets VALUES (2,'Other','Automobile','CSV upload','x','CC0','v1',3,'completed')")
        connection.exec_driver_sql("INSERT INTO dataset_imports VALUES (1,1,'completed')")

    first = migrate(engine)
    second = migrate(engine)
    with engine.connect() as connection:
        datasets = connection.execute(text("SELECT id,publisher,record_count FROM datasets ORDER BY id")).all()
        imports = connection.execute(text("SELECT COUNT(*) FROM dataset_imports")).scalar_one()
        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info('datasets')").all()}

    assert first == {"publisher_column_added": True, "ofcom_rows_backfilled": 1}
    assert second == {"publisher_column_added": False, "ofcom_rows_backfilled": 0}
    assert datasets == [(1, "Ofcom", 2446), (2, "", 3)]
    assert imports == 1
    assert "publisher" in columns
    engine.dispose()
