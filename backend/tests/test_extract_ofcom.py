import csv
import json
from pathlib import Path

from extract_ofcom import OUTPUT_COLUMNS, extract


def write_report(path: Path) -> None:
    rows = [
        ["Ofcom"],
        ["Relative volume of complaints per service: Q1 2020 - Q2 2026"],
        ["", "2020 Q1", "2026 Q2"],
        ["Fixed broadband complaints", "3", "2"],
        [],
        ["Landline complaints per 100,000 customers: Q1 2025 - Q2 2026"],
        ["", "2025 Q1", "2026 Q2", "", ""],
        ["Provider One", "", "1.5", "", ""],
        ["Provider One", "", "1.5", "", ""],  # Duplicate observation is retained.
        ["Provider Two", "0", "2", "", ""],
        ["Note: illustrative note"],
        [],
        ["Fixed broadband complaints per 100,000 customers: Q1 2026 - Q2 2026"],
        ["", "2026 Q1", "2026 Q2"],
        ["Provider Three", "4", "3"],
        [],
        ["Mobile pay monthly complaints per 100,000 customers: Q1 2026 - Q2 2026"],
        ["", "2026 Q1", "2026 Q2"],
        ["Provider Four", "0.4", ""],
        [],
        ["Pay TV complaints per 100,000 customers: Q1 2026 - Q2 2026"],
        ["", "2026 Q1", "2026 Q2", "", ""],
        ["Provider Five", "2", "1", "", ""],
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows(rows)


def read_output(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == OUTPUT_COLUMNS
        return list(reader)


def test_extracts_sections_ranges_values_and_preserves_source(tmp_path):
    source = tmp_path / "source.csv"
    write_report(source)
    original_bytes = source.read_bytes()
    result = extract(source, tmp_path / "out")
    records = read_output(result["normalized_path"])

    assert source.read_bytes() == original_bytes
    assert len(records) == 12
    assert [record["service"] for record in records].count("Landline") == 6
    assert [record["service"] for record in records].count("Fixed broadband") == 2
    assert [record["service"] for record in records].count("Pay-monthly mobile") == 2
    assert [record["service"] for record in records].count("Pay TV") == 2
    assert records[0] == {
        "provider": "Provider One",
        "service": "Landline",
        "quarter": "2025 Q1",
        "complaints_per_100k": "",
        "source_row_number": "8",
        "source_section_title": "Landline complaints per 100,000 customers: Q1 2025 - Q2 2026",
    }
    assert records[1]["quarter"] == "2026 Q2"
    assert records[1]["complaints_per_100k"] == "1.5"
    assert records[3]["provider"] == "Provider One"
    assert records[3]["source_row_number"] == "9"
    assert records[4]["provider"] == "Provider Two"
    assert records[4]["complaints_per_100k"] == "0"
    assert records[8]["complaints_per_100k"] == "0.4"
    assert records[9]["complaints_per_100k"] == ""
    assert records[10]["complaints_per_100k"] == "2"

    summary = result["service_summary"]
    assert summary["Landline"]["provider_count"] == 2
    assert summary["Landline"]["quarter_count"] == 2
    assert summary["Landline"]["observation_count"] == 6
    assert summary["Landline"]["missing_raw_value_count"] == 2
    assert summary["Pay-monthly mobile"]["missing_raw_value_count"] == 1

    metadata = json.loads(result["notes_path"].read_text(encoding="utf-8"))
    assert metadata["notes"][0]["text"] == "Note: illustrative note"
    assert metadata["analytical_missing_value_policy"].find("not zero") >= 0
    assert any("aggregate relative-volume" in item["reason"] for item in metadata["excluded_rows"])


def test_trailing_empty_header_cells_are_not_quarters(tmp_path):
    source = tmp_path / "source.csv"
    write_report(source)
    result = extract(source, tmp_path / "out")
    records = read_output(result["normalized_path"])
    assert all(record["quarter"] for record in records)
    assert len(records) == 12

