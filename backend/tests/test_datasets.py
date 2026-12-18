import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.dataset_importer import DatasetValidationError, fingerprint, parse_csv
from app.main import app


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    # Trio avoids asyncio's Windows Proactor self-pipe initialization, which
    # falls back to a loopback TCP socket pair on this Python build.
    with TestClient(app, backend="trio") as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_models_keep_datasets_separate_from_events(client):
    response = client.post("/api/datasets/import/csv", data={
        "name": "Tiny sample", "industry": "Automobile", "license": "CC0", "version": "v1",
        "required_columns": "brand,price",
    }, files={"file": ("cars.csv", b"brand,price\nA,10\n", "text/csv")})
    assert response.status_code == 200
    assert response.json()["dataset"]["record_count"] == 1
    assert client.get("/api/events").json() == []
    assert client.get("/api/datasets").json()[0]["source_platform"] == "CSV upload"


def test_csv_validation_and_missing_values():
    records, missing = parse_csv(b"name,value\na,\nb,2\n", ["name"])
    assert records == [{"name": "a", "value": ""}, {"name": "b", "value": "2"}]
    assert missing == 1
    with pytest.raises(DatasetValidationError, match="Missing required columns"):
        parse_csv(b"name\na\n", ["price"])
    with pytest.raises(DatasetValidationError, match="duplicate column"):
        parse_csv(b"name,name\na,b\n")


def test_duplicate_records_are_skipped_across_imports(client):
    for _ in range(2):
        response = client.post("/api/datasets/import/csv", data={
            "name": "Cars", "industry": "Automobile", "source_url": "https://example.org/cars",
            "license": "CC0", "version": "1",
        }, files={"file": ("cars.csv", b"brand,price\nA,10\nA,10\nB,20\n", "text/csv")})
        assert response.status_code == 200
    body = response.json()
    assert body["dataset"]["record_count"] == 2
    assert body["import"]["duplicate_count"] == 3
    assert client.get(f"/api/datasets/{body['dataset']['id']}/records").json().__len__() == 2


def test_import_history_statistics_and_validation_errors(client):
    bad = client.post("/api/datasets/import/csv", data={"name": "bad", "industry": "Automobile"},
                      files={"file": ("bad.csv", b"a\n", "text/csv")})
    assert bad.status_code == 422
    failed_import = client.get("/api/datasets/history").json()[0]
    assert failed_import["status"] == "failed"
    assert "at least one data row" in failed_import["errors"][0]
    response = client.post("/api/datasets/import/csv", data={"name": "Retail", "industry": "Retail and E-commerce"},
                           files={"file": ("retail.csv", io.BytesIO(b"sku\n1\n"), "text/csv")})
    dataset_id = response.json()["dataset"]["id"]
    assert client.get("/api/datasets/history", params={"dataset_id": dataset_id}).json()[0]["inserted_count"] == 1
    stats = client.get(f"/api/datasets/{dataset_id}/statistics").json()
    assert stats["record_count"] == 1 and stats["import_count"] == 1
    assert fingerprint({"x": "1"}) == fingerprint({"x": "1"})


def test_dataset_listing_filters_by_industry_and_persists_publisher(client):
    first = client.post("/api/datasets/import/csv", data={
        "name": "Ofcom dataset", "publisher": "Ofcom", "industry": "Telecommunications",
        "source_url": "https://example.org/ofcom", "version": "Q2 2026",
    }, files={"file": ("telecom.csv", b"provider,quarter\nA,2026 Q2\n", "text/csv")})
    second = client.post("/api/datasets/import/csv", data={
        "name": "Car dataset", "publisher": "Example Motors", "industry": "Automobile",
        "source_url": "https://example.org/cars", "version": "v1",
    }, files={"file": ("cars.csv", b"brand,price\nA,10\n", "text/csv")})
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["dataset"]["publisher"] == "Ofcom"
    telecoms = client.get("/api/datasets", params={"industry": "Telecommunications"})
    assert telecoms.status_code == 200
    assert len(telecoms.json()) == 1
    assert telecoms.json()[0]["publisher"] == "Ofcom"


def test_statistics_records_pagination_history_and_missing_values(client):
    response = client.post("/api/datasets/import/csv", data={
        "name": "Pagination sample", "publisher": "Test publisher", "industry": "Telecommunications",
        "source_url": "https://example.org/pagination", "version": "v1",
        "required_columns": "provider,service,quarter,complaints_per_100k",
    }, files={"file": (
        "sample.csv",
        b"provider,service,quarter,complaints_per_100k\nA,Landline,2026 Q1,\nA,Landline,2026 Q2,0\nB,Pay TV,2026 Q2,0.5\n",
        "text/csv",
    )})
    assert response.status_code == 200
    dataset_id = response.json()["dataset"]["id"]
    assert response.json()["import"]["missing_value_count"] == 1

    stats = client.get(f"/api/datasets/{dataset_id}/statistics")
    assert stats.status_code == 200
    assert stats.json()["record_count"] == 3
    assert stats.json()["import_count"] == 1

    page_one = client.get(f"/api/datasets/{dataset_id}/records", params={"offset": 0, "limit": 2})
    page_two = client.get(f"/api/datasets/{dataset_id}/records", params={"offset": 2, "limit": 2})
    assert [row["data"]["complaints_per_100k"] for row in page_one.json()] == ["", "0"]
    assert [row["data"]["complaints_per_100k"] for row in page_two.json()] == ["0.5"]

    history = client.get("/api/datasets/history", params={"dataset_id": dataset_id})
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["inserted_count"] == 3


def test_failed_import_does_not_leave_partial_dataset_records(client):
    source_url = "https://example.org/failed-after-success"
    valid = client.post("/api/datasets/import/csv", data={
        "name": "Rollback sample", "publisher": "Test publisher", "industry": "Telecommunications",
        "source_url": source_url, "version": "v1", "required_columns": "provider,value",
    }, files={"file": ("valid.csv", b"provider,value\nA,1\n", "text/csv")})
    assert valid.status_code == 200
    dataset_id = valid.json()["dataset"]["id"]

    invalid = client.post("/api/datasets/import/csv", data={
        "name": "Rollback sample", "publisher": "Test publisher", "industry": "Telecommunications",
        "source_url": source_url, "version": "v1", "required_columns": "provider,value",
    }, files={"file": ("invalid.csv", b"provider,price\nB,2\n", "text/csv")})
    assert invalid.status_code == 422
    assert len(client.get(f"/api/datasets/{dataset_id}/records").json()) == 1
    stats = client.get(f"/api/datasets/{dataset_id}/statistics").json()
    assert stats["record_count"] == 1
    history = client.get("/api/datasets/history", params={"dataset_id": dataset_id}).json()
    assert [item["status"] for item in history] == ["failed", "completed"]
    assert history[0]["inserted_count"] == 0


def test_database_commit_failure_rolls_back_new_dataset_and_records(client, monkeypatch):
    def fail_commit(self):
        raise RuntimeError("simulated transaction commit failure")

    monkeypatch.setattr(Session, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="simulated transaction commit failure"):
        client.post("/api/datasets/import/csv", data={
            "name": "Commit failure", "industry": "Telecommunications",
        }, files={"file": ("valid.csv", b"provider,value\nA,1\n", "text/csv")})

    monkeypatch.undo()
    assert client.get("/api/datasets").json() == []
    assert client.get("/api/datasets/history").json() == []

