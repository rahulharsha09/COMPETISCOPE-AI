from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from .database import get_db
from .dataset_importer import (
    DatasetValidationError, MAX_CSV_BYTES, MAX_REMOTE_RECORDS,
    fingerprint, load_huggingface, load_kaggle, parse_csv,
)
from .models import DatasetImport, DatasetMetadata, DatasetRecord
from .schemas import INDUSTRIES, RemoteImportRequest

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


def dataset_json(dataset):
    return {
        "id": dataset.id, "name": dataset.name, "publisher": dataset.publisher,
        "industry": dataset.industry,
        "source_platform": dataset.source_platform, "source_url": dataset.source_url,
        "license": dataset.license, "version": dataset.version,
        "imported_at": dataset.imported_at.isoformat(), "record_count": dataset.record_count,
        "import_status": dataset.import_status,
    }


def import_json(item):
    return {
        "id": item.id, "dataset_id": item.dataset_id, "imported_at": item.imported_at.isoformat(),
        "status": item.status, "source_filename": item.source_filename,
        "input_count": item.input_count, "inserted_count": item.inserted_count,
        "duplicate_count": item.duplicate_count, "missing_value_count": item.missing_value_count,
        "error_count": item.error_count, "errors": item.errors or [],
    }


def persist_import(db, *, name, industry, platform, source_url, license_name, version,
                   records, source_filename="", missing_values=0, errors=None, publisher=""):
    errors = errors or []
    if industry not in INDUSTRIES:
        raise HTTPException(400, "Unsupported industry")
    dataset = db.scalar(select(DatasetMetadata).where(
        DatasetMetadata.industry == industry,
        DatasetMetadata.source_url == source_url,
        DatasetMetadata.version == version,
    ))
    if dataset is None:
        dataset = DatasetMetadata(name=name, publisher=publisher, industry=industry, source_platform=platform,
                                  source_url=source_url, license=license_name, version=version)
        db.add(dataset)
        db.flush()
    imported = DatasetImport(dataset_id=dataset.id, status="completed", source_filename=source_filename,
                             input_count=len(records), missing_value_count=missing_values,
                             errors=errors, error_count=len(errors))
    seen, inserted, duplicates = set(), 0, 0
    for record in records:
        key = fingerprint(record)
        if key in seen or db.scalar(select(DatasetRecord.id).where(
                DatasetRecord.dataset_id == dataset.id, DatasetRecord.fingerprint == key)):
            duplicates += 1
            continue
        seen.add(key)
        db.add(DatasetRecord(dataset_id=dataset.id, fingerprint=key, data=record))
        inserted += 1
    imported.inserted_count = inserted
    imported.duplicate_count = duplicates
    dataset.record_count += inserted
    dataset.name, dataset.source_platform = name, platform
    if publisher:
        dataset.publisher = publisher
    dataset.source_url, dataset.license, dataset.version = source_url, license_name, version
    dataset.import_status = "completed"
    dataset.imported_at = datetime.now(timezone.utc)
    db.add(imported)
    db.commit()
    db.refresh(dataset)
    db.refresh(imported)
    return {"dataset": dataset_json(dataset), "import": import_json(imported)}


def persist_failed_import(db, *, name, industry, source_url, license_name, version, filename, error, publisher=""):
    if industry not in INDUSTRIES:
        raise HTTPException(400, "Unsupported industry")
    dataset = db.scalar(select(DatasetMetadata).where(
        DatasetMetadata.industry == industry, DatasetMetadata.source_url == source_url,
        DatasetMetadata.version == version,
    ))
    if dataset is None:
        dataset = DatasetMetadata(name=name, publisher=publisher, industry=industry, source_platform="CSV upload",
                                  source_url=source_url, license=license_name, version=version,
                                  import_status="failed")
        db.add(dataset)
        db.flush()
    item = DatasetImport(dataset_id=dataset.id, status="failed", source_filename=filename,
                         error_count=1, errors=[error])
    dataset.import_status = "failed"
    if publisher:
        dataset.publisher = publisher
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("")
def list_datasets(industry: str | None = None, db: Session = Depends(get_db)):
    query = select(DatasetMetadata).order_by(desc(DatasetMetadata.imported_at))
    if industry:
        if industry not in INDUSTRIES:
            raise HTTPException(400, "Unsupported industry")
        query = query.where(DatasetMetadata.industry == industry)
    return [dataset_json(item) for item in db.scalars(query).all()]


@router.post("/import/csv")
async def import_csv(
    file: UploadFile = File(...), name: str = Form(...), industry: str = Form(...),
    publisher: str = Form(""),
    source_url: str = Form(""), license_name: str = Form("Unspecified", alias="license"),
    version: str = Form(""), required_columns: str = Form(""), db: Session = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(400, "Upload a .csv file")
    content = await file.read(MAX_CSV_BYTES + 1)
    try:
        records, missing = parse_csv(content, [x.strip() for x in required_columns.split(",") if x.strip()])
    except DatasetValidationError as exc:
        item = persist_failed_import(db, name=name, industry=industry,
                                     source_url=source_url or f"upload://{file.filename}",
                                     license_name=license_name, version=version,
                                     filename=file.filename, error=str(exc), publisher=publisher)
        raise HTTPException(422, {"message": str(exc), "import_id": item.id}) from exc
    return persist_import(db, name=name, industry=industry, platform="CSV upload",
                          source_url=source_url or f"upload://{file.filename}", license_name=license_name,
                          version=version, records=records, source_filename=file.filename,
                          missing_values=missing, publisher=publisher)


def import_remote(payload, db, platform):
    if payload.industry not in INDUSTRIES:
        raise HTTPException(400, "Unsupported industry")
    if payload.max_records > MAX_REMOTE_RECORDS:
        raise HTTPException(400, f"max_records cannot exceed {MAX_REMOTE_RECORDS}")
    try:
        if platform == "Hugging Face":
            records = load_huggingface(payload.dataset_id, payload.split, payload.max_records)
            source_url = f"https://huggingface.co/datasets/{payload.dataset_id}"
        else:
            if not payload.filename:
                raise HTTPException(400, "filename is required for Kaggle imports")
            records = load_kaggle(payload.dataset_id, payload.filename, payload.max_records)
            source_url = f"https://www.kaggle.com/datasets/{payload.dataset_id}"
    except HTTPException:
        raise
    except (RuntimeError, DatasetValidationError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return persist_import(db, name=payload.name, industry=payload.industry, platform=platform,
                          source_url=payload.source_url or source_url, license_name=payload.license,
                          version=payload.version, records=records, source_filename=payload.filename,
                          publisher=payload.publisher)


@router.post("/import/huggingface")
def import_huggingface(payload: "RemoteImportRequest", db: Session = Depends(get_db)):
    return import_remote(payload, db, "Hugging Face")


@router.post("/import/kaggle")
def import_kaggle(payload: "RemoteImportRequest", db: Session = Depends(get_db)):
    return import_remote(payload, db, "Kaggle")


@router.get("/history")
def import_history(dataset_id: int | None = None, db: Session = Depends(get_db)):
    query = select(DatasetImport).order_by(desc(DatasetImport.imported_at))
    if dataset_id is not None:
        query = query.where(DatasetImport.dataset_id == dataset_id)
    return [import_json(item) for item in db.scalars(query).all()]


@router.get("/{dataset_id}/statistics")
def dataset_statistics(dataset_id: int, db: Session = Depends(get_db)):
    dataset = db.get(DatasetMetadata, dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset not found")
    imports = db.scalar(select(func.count(DatasetImport.id)).where(DatasetImport.dataset_id == dataset_id)) or 0
    return {**dataset_json(dataset), "import_count": imports}


@router.get("/{dataset_id}/records")
def dataset_records(dataset_id: int, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
                    db: Session = Depends(get_db)):
    if db.get(DatasetMetadata, dataset_id) is None:
        raise HTTPException(404, "Dataset not found")
    query = select(DatasetRecord).where(DatasetRecord.dataset_id == dataset_id).order_by(DatasetRecord.id).offset(offset).limit(limit)
    return [{"id": row.id, "data": row.data, "imported_at": row.imported_at.isoformat()}
            for row in db.scalars(query).all()]


