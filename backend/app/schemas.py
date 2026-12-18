from datetime import date
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, HttpUrl, TypeAdapter, ValidationError, field_validator, ConfigDict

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


AUTOMOBILE_COMPETITORS = (
    "Tata Motors",
    "Mahindra & Mahindra",
    "Maruti Suzuki",
    "Hyundai Motor India",
)


class ManualEvidenceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    competitor_name: str = Field(min_length=2, max_length=180)
    industry: str = Field(min_length=1, max_length=80)
    event_type: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=500)
    source_url: str = Field(min_length=1, max_length=1200)
    source_name: str = Field(min_length=1, max_length=200)
    published_at: date
    summary: str = Field(min_length=1, max_length=2000)

    @field_validator("competitor_name", "industry", "event_type", "title", "source_name", "summary")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field is required")
        return value

    @field_validator("competitor_name")
    @classmethod
    def require_supported_competitor(cls, value: str) -> str:
        if value not in AUTOMOBILE_COMPETITORS:
            raise ValueError("Unsupported automobile competitor")
        return value

    @field_validator("industry")
    @classmethod
    def require_automobile_industry(cls, value: str) -> str:
        if value != "Automobile":
            raise ValueError("Manual evidence intake supports the Automobile industry only")
        return value

    @field_validator("source_url")
    @classmethod
    def validate_http_source_url(cls, value: str) -> str:
        value = value.strip()
        raw_url = urlsplit(value)
        if (raw_url.scheme.lower() not in {"http", "https"} or not raw_url.netloc
                or not raw_url.hostname or raw_url.username is not None or raw_url.password is not None):
            raise ValueError("Source URL must be a valid HTTP or HTTPS URL")
        try:
            parsed = TypeAdapter(HttpUrl).validate_python(value)
        except (ValidationError, ValueError) as exc:
            raise ValueError("Source URL must be a valid HTTP or HTTPS URL") from exc
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("Source URL must be a valid HTTP or HTTPS URL")
        return value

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
