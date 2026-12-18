"""Extract Ofcom's report-style Q2 2026 CSV into provider/quarter observations.

Run from the repository root with:
    python backend/extract_ofcom.py

The source report remains untouched. The normalized CSV stores source cell values
as strings (an empty source cell stays an empty CSV field). The companion JSON
documents how consumers may interpret those empty fields as null analytically;
they must never be interpreted as zero.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
DEFAULT_SOURCE = ROOT / "data" / "q2-2026-summary-csv.csv"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "processed"
SOURCE_URL = (
    "https://www.ofcom.org.uk/phones-and-broadband/service-quality/"
    "latest-telecoms-and-pay-tv-complaints-revealed-q2-26"
)
OUTPUT_COLUMNS = [
    "provider",
    "service",
    "quarter",
    "complaints_per_100k",
    "source_row_number",
    "source_section_title",
]
QUARTER_RE = re.compile(r"^\d{4} Q[1-4]$")
SECTIONS = (
    ("Landline complaints per 100,000", "Landline"),
    ("Fixed broadband complaints per 100,000", "Fixed broadband"),
    ("Mobile pay monthly complaints per 100,000", "Pay-monthly mobile"),
    ("Pay TV complaints per 100,000", "Pay TV"),
)


class ExtractionError(ValueError):
    """Raised when the source does not match the expected report structure."""


def _read_source(path: Path) -> tuple[list[list[str]], str, str]:
    raw = path.read_bytes()
    encoding = "utf-8-sig"
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError as exc:
        raise ExtractionError("Source CSV must be UTF-8 encoded") from exc
    try:
        delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    return rows, encoding, delimiter


def _find_sections(rows: list[list[str]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for row_index, row in enumerate(rows):
        title = row[0].strip() if row else ""
        match = next(((prefix, service) for prefix, service in SECTIONS if title.startswith(prefix)), None)
        if not match:
            continue
        _, service = match
        header_index = None
        for candidate_index in range(row_index + 1, len(rows)):
            candidate = rows[candidate_index]
            if any(QUARTER_RE.fullmatch(cell.strip()) for cell in candidate):
                header_index = candidate_index
                break
            if candidate and candidate[0].strip().startswith("Note:"):
                break
        if header_index is None:
            raise ExtractionError(f"No quarter header found below section title on row {row_index + 1}")

        # Keep only actual named quarter columns. The first header cell is blank
        # in Ofcom's file, and some sections also have unused trailing cells.
        header = rows[header_index]
        quarter_columns = [(index, value) for index, value in enumerate(header) if QUARTER_RE.fullmatch(value.strip())]
        if not quarter_columns:
            raise ExtractionError(f"No named quarters in header row {header_index + 1}")
        if len({quarter for _, quarter in quarter_columns}) != len(quarter_columns):
            raise ExtractionError(f"Duplicate quarter names in header row {header_index + 1}")
        found.append({
            "service": service,
            "title_row_index": row_index,
            "header_row_index": header_index,
            "title": row[0],
            "quarters": quarter_columns,
        })
    if len(found) != len(SECTIONS):
        raise ExtractionError(f"Expected {len(SECTIONS)} provider sections, found {len(found)}")
    return found


def extract(source_path: Path, output_dir: Path) -> dict[str, Any]:
    """Extract normalized observations and a provenance/exclusion sidecar."""
    rows, encoding, delimiter = _read_source(source_path)
    sections = _find_sections(rows)
    title_indexes = {section["title_row_index"] for section in sections}
    header_indexes = {section["header_row_index"] for section in sections}
    row_to_section: dict[int, dict[str, Any]] = {}
    for section in sections:
        start = section["header_row_index"] + 1
        for index in range(start, len(rows)):
            row = rows[index]
            if not any(cell.strip() for cell in row):
                break
            if row[0].strip().startswith("Note:"):
                break
            if any(QUARTER_RE.fullmatch(cell.strip()) for cell in row):
                break
            row_to_section[index] = section

    observations: list[dict[str, str]] = []
    provider_sets: dict[str, set[str]] = defaultdict(set)
    quarter_sets: dict[str, set[str]] = defaultdict(set)
    missing_by_service: dict[str, int] = defaultdict(int)
    provider_indexes = set(row_to_section)

    for row_index, section in sorted(row_to_section.items()):
        row = rows[row_index]
        provider = row[0] if row else ""
        if not provider.strip():
            raise ExtractionError(f"Missing provider label on source row {row_index + 1}")
        for column_index, quarter in section["quarters"]:
            if column_index >= len(row):
                value = ""
            else:
                value = row[column_index]
            if not quarter.strip():
                raise ExtractionError(f"Missing quarter on source row {row_index + 1}")
            observations.append({
                "provider": provider,
                "service": section["service"],
                "quarter": quarter,
                "complaints_per_100k": value,
                "source_row_number": str(row_index + 1),
                "source_section_title": section["title"],
            })
            provider_sets[section["service"]].add(provider)
            quarter_sets[section["service"]].add(quarter)
            if value == "":
                missing_by_service[section["service"]] += 1

    # Preserve all non-observation rows, including the excluded aggregate table,
    # report headings, blank separators, and explanatory notes with source rows.
    excluded_rows = []
    notes = []
    for index, row in enumerate(rows):
        if index in provider_indexes:
            continue
        if not any(cell.strip() for cell in row):
            excluded_rows.append({"source_row_number": index + 1, "reason": "blank separator", "raw_cells": row})
            continue
        first = row[0].strip() if row else ""
        if first.startswith("Note:"):
            notes.append({"source_row_number": index + 1, "text": row[0], "raw_cells": row})
            excluded_rows.append({"source_row_number": index + 1, "reason": "explanatory note; preserved in notes", "raw_cells": row})
        elif index in title_indexes:
            excluded_rows.append({"source_row_number": index + 1, "reason": "provider section title; retained as observation context", "raw_cells": row})
        elif index in header_indexes:
            excluded_rows.append({"source_row_number": index + 1, "reason": "quarter header; used to label observations", "raw_cells": row})
        elif "Relative volume of complaints" in first or index in range(5, 11):
            excluded_rows.append({"source_row_number": index + 1, "reason": "aggregate relative-volume section; excluded from provider-level observations", "raw_cells": row})
        else:
            excluded_rows.append({"source_row_number": index + 1, "reason": "report metadata or non-provider row; preserved here", "raw_cells": row})

    output_dir.mkdir(parents=True, exist_ok=True)
    normalized_path = output_dir / "ofcom_q2_2026_normalized.csv"
    notes_path = output_dir / "ofcom_q2_2026_notes.json"
    with normalized_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(observations)

    service_summary = {}
    for _, service in SECTIONS:
        records = [item for item in observations if item["service"] == service]
        service_summary[service] = {
            "provider_count": len(provider_sets[service]),
            "quarter_count": len(quarter_sets[service]),
            "observation_count": len(records),
            "missing_raw_value_count": missing_by_service[service],
        }
    metadata = {
        "dataset": "Ofcom Q2 2026 Telecoms and Pay-TV Complaints",
        "publisher": "Ofcom",
        "source_url": SOURCE_URL,
        "reporting_period": "Q2 2026 (April–June 2026)",
        "source_file": source_path.name,
        "source_file_size_bytes": source_path.stat().st_size,
        "source_encoding": encoding,
        "source_delimiter": delimiter,
        "license": "Not confirmed for this specific release; catalogue series entry lists UK Open Government Licence, but is stale.",
        "analytical_missing_value_policy": "An empty complaints_per_100k source cell may be represented as null in a separate analytical representation. It is not zero. The normalized CSV preserves it as an empty string.",
        "source_column_mapping": {
            "provider": "source first cell (source header is empty)",
            "service": "derived from exact source section title",
            "quarter": "exact source quarter header cell",
            "complaints_per_100k": "exact source value cell, retained as a string",
        },
        "sections": [
            {
                "service": section["service"],
                "source_section_title": section["title"],
                "title_row_number": section["title_row_index"] + 1,
                "header_row_number": section["header_row_index"] + 1,
                "data_row_numbers": [i + 1 for i in sorted(row_to_section) if row_to_section[i] is section],
                "quarters": [quarter for _, quarter in section["quarters"]],
                **service_summary[section["service"]],
            }
            for section in sections
        ],
        "totals": {
            "observation_count": len(observations),
            "missing_raw_value_count": sum(missing_by_service.values()),
            "excluded_row_count": len(excluded_rows),
        },
        "notes": notes,
        "excluded_rows": excluded_rows,
    }
    notes_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "normalized_path": normalized_path,
        "notes_path": notes_path,
        "service_summary": service_summary,
        "total_observations": len(observations),
        "missing_value_count": sum(missing_by_service.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    result = extract(args.source, args.output_dir)
    print(f"Wrote {result['normalized_path']}")
    print(f"Wrote {result['notes_path']}")
    print(f"Total observations: {result['total_observations']}")
    print(f"Missing raw values: {result['missing_value_count']}")
    for service, summary in result["service_summary"].items():
        print(f"{service}: {summary}")


if __name__ == "__main__":
    main()
