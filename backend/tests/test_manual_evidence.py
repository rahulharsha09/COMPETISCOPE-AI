from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import add_event, add_manual_event, app, list_events
from app.memory import _retain_event_with_client
from app.schemas import EventCreate, ManualEvidenceCreate
from migrations.add_event_collection_method import migrate


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)
    session = testing_session()
    monkeypatch.setattr("app.main.retain_event", lambda event: None)
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    def override_db():
        session = testing_session()
        try:
            yield session
        finally:
            session.close()

    original_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_db
    monkeypatch.setattr("app.main.retain_event", lambda event: None)

    try:
        with TestClient(app, backend="trio") as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original_overrides)
        try:
            Base.metadata.drop_all(bind=engine)
        finally:
            engine.dispose()


def valid_payload(**overrides):
    payload = {
        "competitor_name": "Tata Motors",
        "industry": "Automobile",
        "event_type": "Product announcement",
        "title": "A source headline entered by the user",
        "source_url": "https://publisher.example/news/item?id=17",
        "source_name": "Publisher Example",
        "published_at": "2026-12-18",
        "summary": "A concise summary written by the user.",
    }
    return {**payload, **overrides}


def submit_manual(db, payload):
    validated = ManualEvidenceCreate.model_validate(payload)
    return add_manual_event(validated, db)


def events(db):
    return list_events(industry=None, limit=50, db=db)


def test_manual_event_is_stored_as_non_sample_with_manual_provenance(db):
    body = submit_manual(db, valid_payload())

    assert body["competitor_name"] == "Tata Motors"
    assert body["industry"] == "Automobile"
    assert body["source_name"] == "Publisher Example"
    assert body["source_url"] == "https://publisher.example/news/item?id=17"
    assert body["published_at"] == "2026-12-18"
    assert body["summary"] == "A concise summary written by the user."
    assert body["is_sample"] is False
    assert body["collection_method"] == "manual"
    assert len(events(db)) == 1


@pytest.mark.parametrize("competitor", [
    "Tata Motors", "Mahindra & Mahindra", "Maruti Suzuki", "Hyundai Motor India",
])
def test_all_four_automobile_competitors_are_supported(competitor):
    validated = ManualEvidenceCreate.model_validate(valid_payload(competitor_name=competitor))
    assert validated.competitor_name == competitor


@pytest.mark.parametrize("missing_field", [
    "competitor_name", "industry", "event_type", "title", "source_url",
    "source_name", "published_at", "summary",
])
def test_manual_event_rejects_each_missing_required_field(db, missing_field):
    payload = valid_payload()
    del payload[missing_field]

    with pytest.raises(ValidationError):
        submit_manual(db, payload)
    assert events(db) == []


@pytest.mark.parametrize("source_url", [
    "not-a-url", "ftp://publisher.example/article", "https:///missing-host", "https://user:pass@publisher.example/a",
    "https://bad host.example/article", "https://publisher.example:70000/article",
    "https://publisher.example:not-a-port/article", "https://[2001:db8::1/article",
])
def test_manual_event_rejects_invalid_source_urls(db, source_url):
    with pytest.raises(ValidationError):
        submit_manual(db, valid_payload(source_url=source_url))
    assert events(db) == []


@pytest.mark.parametrize("competitor", ["Unknown Motors", "Mahindra", "Hyundai"])
def test_manual_event_accepts_only_the_four_supported_competitors(db, competitor):
    with pytest.raises(ValidationError):
        submit_manual(db, valid_payload(competitor_name=competitor))
    assert events(db) == []


def test_manual_event_rejects_duplicates_without_promoting_existing_sample(db):
    url = "https://publisher.example/news/item?id=17"
    sample = add_event(EventCreate.model_validate({
        "industry": "Automobile", "competitor_name": "Tata Motors", "event_type": "Test",
        "title": "Synthetic sample", "summary": "SAMPLE DATA", "source_url": url,
        "source_name": "SAMPLE DATA", "published_at": "Sample date", "is_sample": True,
    }), db)
    assert sample["is_sample"] is True

    with pytest.raises(HTTPException) as error:
        submit_manual(db, valid_payload(source_url=url))

    assert error.value.status_code == 409
    stored = events(db)
    assert len(stored) == 1
    assert stored[0]["is_sample"] is True
    assert stored[0]["collection_method"] == "sample"


def test_manual_event_does_not_accept_client_sample_flag(db):
    with pytest.raises(ValidationError):
        submit_manual(db, valid_payload(is_sample=True))
    assert events(db) == []


@pytest.mark.parametrize("source_url", [
    "http://publisher.example/article",
    "https://publisher.example/article?id=17",
    "https://192.0.2.10:8443/article",
    "http://[2001:db8::1]/article",
])
def test_manual_event_accepts_valid_http_urls(source_url):
    validated = ManualEvidenceCreate.model_validate(valid_payload(source_url=source_url))
    assert validated.source_url == source_url


def test_http_manual_submission_returns_created_event(client):
    response = client.post("/api/events/manual", json=valid_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["competitor_name"] == "Tata Motors"
    assert body["source_url"] == valid_payload()["source_url"]
    assert body["is_sample"] is False
    assert body["collection_method"] == "manual"
    assert client.get("/api/events").json() == [body]


def test_http_manual_submission_rejects_missing_fields(client):
    payload = valid_payload()
    del payload["summary"]
    assert client.post("/api/events/manual", json=payload).status_code == 422
    assert client.get("/api/events").json() == []


def test_http_manual_submission_rejects_invalid_url(client):
    response = client.post("/api/events/manual", json=valid_payload(source_url="https://publisher.example:70000/a"))
    assert response.status_code == 422
    assert client.get("/api/events").json() == []


def test_http_manual_submission_rejects_unsupported_competitor(client):
    response = client.post("/api/events/manual", json=valid_payload(competitor_name="Unknown Motors"))
    assert response.status_code == 422
    assert client.get("/api/events").json() == []


@pytest.mark.parametrize("protected_field", ["is_sample", "collection_method"])
def test_http_manual_submission_rejects_client_controlled_provenance(client, protected_field):
    response = client.post("/api/events/manual", json=valid_payload(**{protected_field: False if protected_field == "is_sample" else "manual"}))
    assert response.status_code == 422
    assert client.get("/api/events").json() == []


def test_http_duplicate_manual_source_url_returns_conflict(client):
    first = client.post("/api/events/manual", json=valid_payload())
    duplicate = client.post("/api/events/manual", json=valid_payload())

    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert len(client.get("/api/events").json()) == 1


def test_http_hindsight_failure_keeps_committed_event(client, monkeypatch):
    def fail_retain(event):
        raise RuntimeError("simulated Hindsight outage")

    monkeypatch.setattr("app.main.retain_event", fail_retain)
    response = client.post("/api/events/manual", json=valid_payload())

    assert response.status_code == 201
    assert response.json()["memory_status"] == "failed"
    stored = client.get("/api/events").json()
    assert len(stored) == 1
    assert stored[0]["collection_method"] == "manual"
    assert stored[0]["is_sample"] is False


def test_hindsight_retains_manual_metadata_and_user_summary_only():
    retained = {}

    class FakeClient:
        def create_bank(self, **kwargs):
            return None

        def retain(self, **kwargs):
            retained.update(kwargs)

    event = SimpleNamespace(
        industry="Automobile", competitor_name="Tata Motors", event_type="Product announcement",
        title="Headline", summary="User-authored summary", published_at="2026-12-18",
        source_name="Publisher Example", source_url="https://publisher.example/story",
        is_sample=False, collection_method="manual",
    )

    _retain_event_with_client(FakeClient(), event)

    content = retained["content"]
    assert "Collection method: manual" in content
    assert "User-written summary: User-authored summary" in content
    assert "Source: Publisher Example" in content
    assert "Source URL: https://publisher.example/story" in content
    assert "not independently verified" in retained["context"]
    assert "full article" not in content.lower()


def test_event_collection_method_migration_is_additive_and_idempotent():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE events (id INTEGER PRIMARY KEY, source_url VARCHAR(1200) NOT NULL)"
        )
        connection.exec_driver_sql("INSERT INTO events (id, source_url) VALUES (1, 'https://example.org/a')")

    assert migrate(engine) is True
    assert migrate(engine) is False
    with engine.connect() as connection:
        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info('events')").all()}
        event_rows = connection.exec_driver_sql("SELECT id, source_url FROM events").all()
    assert "collection_method" in columns
    assert event_rows == [(1, "https://example.org/a")]
    engine.dispose()
