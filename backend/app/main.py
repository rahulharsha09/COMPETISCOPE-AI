import logging

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import select, desc
from .database import Base, engine, get_db
from .models import Competitor, IntelligenceEvent
from .schemas import INDUSTRIES, CompetitorCreate, EventCreate, ManualEvidenceCreate, AnalysisRequest
from .config import APP_NAME, FRONTEND_ORIGIN
from .memory import retain_event, recall_events, reflect_events, MemoryUnavailable
from .agent import analyze
from .collector import collect_rss
from .datasets_api import router as datasets_router
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

Base.metadata.create_all(bind=engine)
app = FastAPI(title=APP_NAME, version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=[FRONTEND_ORIGIN, "http://localhost:5173"],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(datasets_router)

@app.get("/api/health")
def health():
    return {"status": "ok", "app": APP_NAME, "industries": len(INDUSTRIES)}

@app.get("/api/industries")
def industries():
    return [{"name": x} for x in INDUSTRIES]

@app.get("/api/competitors")
def list_competitors(industry: str | None = None, db: Session = Depends(get_db)):
    q = select(Competitor).order_by(Competitor.name)
    if industry:
        q = q.where(Competitor.industry == industry)
    return [{"id": c.id, "industry": c.industry, "name": c.name, "website": c.website}
            for c in db.scalars(q).all()]

@app.post("/api/competitors")
def add_competitor(payload: CompetitorCreate, db: Session = Depends(get_db)):
    if payload.industry not in INDUSTRIES:
        raise HTTPException(400, "Unsupported industry")
    c = Competitor(**payload.model_dump())
    db.add(c); db.commit(); db.refresh(c)
    return {"id": c.id, "industry": c.industry, "name": c.name, "website": c.website}

@app.get("/api/events")
def list_events(industry: str | None = None, limit: int = 50, db: Session = Depends(get_db)):
    q = select(IntelligenceEvent).order_by(desc(IntelligenceEvent.collected_at)).limit(min(limit, 200))
    if industry:
        q = q.where(IntelligenceEvent.industry == industry)
    return [event_json(e) for e in db.scalars(q).all()]

def event_json(e):
    return {"id": e.id, "industry": e.industry, "competitor_name": e.competitor_name,
            "event_type": e.event_type, "title": e.title, "summary": e.summary,
            "source_url": e.source_url, "source_name": e.source_name,
            "published_at": e.published_at, "collected_at": e.collected_at.isoformat(),
            "is_sample": e.is_sample,
            "collection_method": "sample" if e.is_sample else getattr(e, "collection_method", "automatic"),
            "memory_status": e.memory_status}

def _create_event(payload: EventCreate, db: Session, collection_method: str,
                  duplicate_conflict: bool = False):
    if payload.industry not in INDUSTRIES:
        raise HTTPException(400, "Unsupported industry")
    existing = db.scalar(select(IntelligenceEvent).where(IntelligenceEvent.source_url == payload.source_url))
    if existing:
        if duplicate_conflict:
            raise HTTPException(409, "An event with this source URL already exists")
        return event_json(existing)
    competitor = db.scalar(select(Competitor).where(
        Competitor.industry == payload.industry, Competitor.name == payload.competitor_name))
    e = IntelligenceEvent(**payload.model_dump(), competitor_id=competitor.id if competitor else None,
                          collection_method=collection_method)
    db.add(e); db.commit(); db.refresh(e)
    try:
        retain_event(e)
        e.memory_status = "stored"
    except MemoryUnavailable as exc:
        e.memory_status = "not_configured"
        logger.warning("Hindsight storage unavailable for event id=%s", e.id, exc_info=True)
    except Exception:
        e.memory_status = "failed"
        logger.exception("Hindsight storage failed for event id=%s", e.id)
    db.commit()
    return event_json(e)


@app.post("/api/events")
def add_event(payload: EventCreate, db: Session = Depends(get_db)):
    return _create_event(payload, db, "sample" if payload.is_sample else "automatic")


@app.post("/api/events/manual", status_code=201)
def add_manual_event(payload: ManualEvidenceCreate, db: Session = Depends(get_db)):
    event_payload = EventCreate(
        industry=payload.industry,
        competitor_name=payload.competitor_name,
        event_type=payload.event_type,
        title=payload.title,
        source_url=payload.source_url,
        source_name=payload.source_name,
        published_at=payload.published_at.isoformat(),
        summary=payload.summary,
        is_sample=False,
    )
    return _create_event(event_payload, db, "manual", duplicate_conflict=True)

@app.post("/api/collect/rss")
def collect_rss_events(industry: str, competitor_name: str, db: Session = Depends(get_db)):
    if industry not in INDUSTRIES:
        raise HTTPException(400, "Unsupported industry")
    try:
        items = collect_rss()
    except Exception as exc:
        raise HTTPException(502, f"RSS collection failed: {exc}")
    created = []
    for item in items:
        # RSS items are candidates, not automatically attributed facts.
        # The competitor name must appear in title/summary before associating.
        text = (item["title"] + " " + item["summary"]).lower()
        if competitor_name.lower() not in text:
            continue
        payload = EventCreate(industry=industry, competitor_name=competitor_name,
            event_type="Public news", title=item["title"], summary=item["summary"],
            source_url=item["source_url"], source_name=item["source_name"],
            published_at=item["published_at"], is_sample=False)
        created.append(_create_event(payload, db, "rss"))
    return {"scanned": len(items), "matched": len(created), "events": created}

@app.post("/api/analyze")
def run_analysis(payload: AnalysisRequest):
    if payload.industry not in INDUSTRIES:
        raise HTTPException(400, "Unsupported industry")
    try:
        return analyze(payload.industry, payload.competitor_name, payload.question)
    except MemoryUnavailable as exc:
        raise HTTPException(503, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"Analysis failed: {exc}")

@app.post("/api/memory/recall")
def memory_recall(payload: AnalysisRequest):
    try:
        return {"results": recall_events(payload.industry, f"{payload.competitor_name}: {payload.question}")}
    except Exception as exc:
        raise HTTPException(503, str(exc))

@app.post("/api/memory/reflect")
def memory_reflect(payload: AnalysisRequest):
    try:
        return reflect_events(payload.industry, f"{payload.competitor_name}: {payload.question}")
    except Exception as exc:
        raise HTTPException(503, str(exc))
