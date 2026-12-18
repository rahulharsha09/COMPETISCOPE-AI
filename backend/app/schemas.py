from pydantic import BaseModel, HttpUrl, Field
from typing import Optional

INDUSTRIES = [
    "IT and Software", "Automobile", "Banking and Finance",
    "Retail and E-commerce", "Telecommunications"
]

class CompetitorCreate(BaseModel):
    industry: str
    name: str = Field(min_length=2, max_length=180)
    website: str = ""

class EventCreate(BaseModel):
    industry: str
    competitor_name: str
    event_type: str = "Market update"
    title: str
    summary: str
    source_url: str
    source_name: str = "Manual entry"
    published_at: str = ""
    is_sample: bool = False

class AnalysisRequest(BaseModel):
    industry: str
    competitor_name: str
    question: str = Field(min_length=5, max_length=2000)

class RemoteImportRequest(BaseModel):
    name: str = Field(min_length=1, max_length=240)
    publisher: str = Field(default="", max_length=240)
    industry: str
    dataset_id: str = Field(min_length=1, max_length=300)
    license: str = Field(default="Unspecified", max_length=240)
    version: str = Field(default="", max_length=120)
    source_url: str = ""
    split: str = "train"
    filename: str = ""
    max_records: int = Field(default=500, ge=1, le=1000)
