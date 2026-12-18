import sys
from types import ModuleType, SimpleNamespace

import pytest

from app import agent


class FakeGroq:
    prompts = []

    def __init__(self, **kwargs):
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create_completion)
        )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def create_completion(self, **kwargs):
        self.prompts.append(kwargs["messages"][0]["content"])
        message = SimpleNamespace(content="Evidence-based response")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def groq_client(monkeypatch):
    FakeGroq.prompts = []
    groq_module = ModuleType("groq")
    groq_module.Groq = FakeGroq
    monkeypatch.setitem(sys.modules, "groq", groq_module)
    monkeypatch.setattr(agent, "GROQ_API_KEY", "test-key")
    return FakeGroq


@pytest.mark.parametrize("competitor, record_text", [
    ("Tata Motors", "Tata Motors announced a new vehicle platform using synthetic fuels."),
    ("Mahindra & Mahindra", "Mahindra discussed a fictional product concept as part of a design exercise."),
    ("Maruti Suzuki", "Maruti Suzuki released test data from its latest vehicle crash program."),
])
def test_legitimate_business_reports_are_eligible_groq_evidence(monkeypatch, groq_client, competitor, record_text):
    monkeypatch.setattr(agent, "recall_events", lambda industry, query: [{"type": "memory", "text": record_text}])

    result = agent.analyze("Automobile", competitor, "What changed?")

    assert result["mode"] == "groq+hindsight"
    assert len(groq_client.prompts) == 1
    assert record_text in groq_client.prompts[0]


def test_sample_and_internal_test_records_are_excluded_from_groq(monkeypatch, groq_client):
    sample = {"type": "memory", "text": "COMPETISCOPE Test Competitor: Hindsight integration test record."}
    eligible = {"type": "memory", "text": "Tata Motors announced a new passenger vehicle."}
    monkeypatch.setattr(agent, "recall_events", lambda industry, query: [sample, eligible])

    agent.analyze("Automobile", "Tata Motors", "What changed?")

    assert len(groq_client.prompts) == 1
    assert "Tata Motors announced a new passenger vehicle." in groq_client.prompts[0]
    assert "COMPETISCOPE Test Competitor" not in groq_client.prompts[0]


@pytest.mark.parametrize("records", [
    [],
    [{"type": "memory", "text": "Sample data: true. Test event: internal integration fixture."}],
    [{"type": "test", "text": "Internal Hindsight client cleanup check."}],
    [{"type": "memory", "text": "COMPETISCOPE Test Competitor: application integration test."}],
])
def test_empty_or_sample_only_memories_bypass_groq(monkeypatch, groq_client, records):
    monkeypatch.setattr(agent, "recall_events", lambda industry, query: records)

    result = agent.analyze("Automobile", "Tata Motors", "What changed?")

    assert result["mode"] == "memory-only"
    assert "insufficient" in result["answer"].lower()
    assert groq_client.prompts == []
