import csv
import hashlib
import io
import json
from typing import Iterable

MAX_CSV_BYTES = 25 * 1024 * 1024
MAX_REMOTE_RECORDS = 1000


class DatasetValidationError(ValueError):
    pass


def parse_csv(content: bytes, required_columns: Iterable[str] = ()) -> tuple[list[dict], int]:
    if len(content) > MAX_CSV_BYTES:
        raise DatasetValidationError(f"CSV exceeds the {MAX_CSV_BYTES // (1024 * 1024)} MB upload limit")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DatasetValidationError("CSV must use UTF-8 encoding") from exc
    reader = csv.DictReader(io.StringIO(text, newline=""))
    headers = reader.fieldnames
    if not headers or any(not h or not h.strip() for h in headers):
        raise DatasetValidationError("CSV must contain non-empty column names")
    if len(set(headers)) != len(headers):
        raise DatasetValidationError("CSV contains duplicate column names")
    missing = sorted(set(required_columns) - set(headers))
    if missing:
        raise DatasetValidationError("Missing required columns: " + ", ".join(missing))
    records, missing_values = [], 0
    for line_number, row in enumerate(reader, start=2):
        if None in row:
            raise DatasetValidationError(f"Row {line_number} has more values than the header")
        normalized = {key: (value.strip() if value is not None else "") for key, value in row.items()}
        if not any(normalized.values()):
            continue
        missing_values += sum(value == "" for value in normalized.values())
        records.append(normalized)
    if not records:
        raise DatasetValidationError("CSV must contain at least one data row")
    return records, missing_values


def fingerprint(record: dict) -> str:
    canonical = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_huggingface(dataset_id: str, split: str, max_records: int) -> list[dict]:
    """Explicit, bounded streaming load. Never called implicitly during app startup."""
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError("Hugging Face importer requires the optional 'datasets' package") from exc
    stream = load_dataset(dataset_id, split=split, streaming=True)
    return [dict(row) for _, row in zip(range(max_records), stream)]


def load_kaggle(dataset_id: str, filename: str, max_records: int) -> list[dict]:
    """Explicit, file-specific Kaggle load using backend credentials and a bounded reader."""
    try:
        import kagglehub
    except ImportError as exc:
        raise RuntimeError("Kaggle importer requires the optional 'kagglehub' package") from exc
    import os
    import pandas as pd
    path = kagglehub.dataset_download(dataset_id, path=filename)
    if os.path.getsize(path) > MAX_CSV_BYTES:
        raise DatasetValidationError("Selected Kaggle file exceeds the 25 MB import limit")
    frame = pd.read_csv(path, nrows=max_records, dtype=str, keep_default_na=False)
    return frame.to_dict(orient="records")
