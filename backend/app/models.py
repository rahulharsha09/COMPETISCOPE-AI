from sqlalchemy import String, Text, DateTime, Boolean, ForeignKey, UniqueConstraint, Integer, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime, timezone
from .database import Base

class Competitor(Base):
    __tablename__ = "competitors"
    id: Mapped[int] = mapped_column(primary_key=True)
    industry: Mapped[str] = mapped_column(String(80), index=True)
    name: Mapped[str] = mapped_column(String(180), index=True)
    website: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    events = relationship("IntelligenceEvent", back_populates="competitor")

class IntelligenceEvent(Base):
    __tablename__ = "events"
    __table_args__ = (UniqueConstraint("source_url", name="uq_event_source_url"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    competitor_id: Mapped[int | None] = mapped_column(ForeignKey("competitors.id"), nullable=True)
    industry: Mapped[str] = mapped_column(String(80), index=True)
    competitor_name: Mapped[str] = mapped_column(String(180), index=True)
    event_type: Mapped[str] = mapped_column(String(100), default="Market update")
    title: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(String(1200))
    source_name: Mapped[str] = mapped_column(String(200), default="Public source")
    published_at: Mapped[str] = mapped_column(String(80), default="")
    collection_method: Mapped[str] = mapped_column(String(40), default="automatic", server_default="automatic")
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    memory_status: Mapped[str] = mapped_column(String(40), default="pending")
    competitor = relationship("Competitor", back_populates="events")


class DatasetMetadata(Base):
    """Analytical datasets are deliberately separate from intelligence events."""
    __tablename__ = "datasets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(240), index=True)
    publisher: Mapped[str] = mapped_column(String(240), default="", server_default="")
    industry: Mapped[str] = mapped_column(String(80), index=True)
    source_platform: Mapped[str] = mapped_column(String(40))
    source_url: Mapped[str] = mapped_column(String(1200))
    license: Mapped[str] = mapped_column(String(240), default="Unspecified")
    version: Mapped[str] = mapped_column(String(120), default="")
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    import_status: Mapped[str] = mapped_column(String(40), default="pending")
    imports = relationship("DatasetImport", back_populates="dataset", cascade="all, delete-orphan")
    records = relationship("DatasetRecord", back_populates="dataset", cascade="all, delete-orphan")


class DatasetImport(Base):
    __tablename__ = "dataset_imports"
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"), index=True)
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    status: Mapped[str] = mapped_column(String(40), default="pending")
    source_filename: Mapped[str] = mapped_column(String(300), default="")
    input_count: Mapped[int] = mapped_column(Integer, default=0)
    inserted_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    missing_value_count: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    dataset = relationship("DatasetMetadata", back_populates="imports")


class DatasetRecord(Base):
    __tablename__ = "dataset_records"
    __table_args__ = (UniqueConstraint("dataset_id", "fingerprint", name="uq_dataset_record_fingerprint"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict] = mapped_column(JSON)
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    dataset = relationship("DatasetMetadata", back_populates="records")
