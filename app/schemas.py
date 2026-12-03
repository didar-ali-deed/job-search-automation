"""Pydantic schemas for request/response validation."""
from typing import List, Optional, Dict, Any
from datetime import date, datetime
from pydantic import BaseModel, Field, HttpUrl, ConfigDict, field_validator


class SearchRequest(BaseModel):
    job_titles: List[str] = Field(..., min_length=1, description="List of dynamic job titles to search")
    mode: str = Field(default="pakistan_all", description="Search mode: pakistan_all, remote_pakistan, overseas, pakistan_onsite")
    max_results_per_title: int = Field(default=20, ge=1, le=100)


class SearchOptionItem(BaseModel):
    mode: str
    title: str
    description: str
    country: str


class SearchTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_titles: List[str]
    mode: str
    status: str
    total_found: int
    verified_open_count: int
    error_message: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_title: str
    company: str
    location: str
    country: str
    work_mode: str
    employment_type: Optional[str] = None
    experience_level: Optional[str] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    salary_currency: Optional[str] = None
    required_skills: Optional[str] = None
    original_vacancy_url: str
    official_career_url: Optional[str] = None
    direct_apply_url: Optional[str] = None
    source_domain: Optional[str] = None
    description: Optional[str] = None
    relevance_score: int = 0
    score_breakdown: str = "{}"
    job_track: str = "other"
    vacancy_status: str
    verification_notes: Optional[str] = None
    last_verified_at: Optional[datetime] = None
    visa_sponsorship: Optional[str] = "Not mentioned"
    publication_date: Optional[str] = None
    application_deadline: Optional[str] = None
    tracking_status: str = "new"
    application_notes: Optional[str] = None
    closing_soon: bool = False
    is_bookmarked: bool = False
    created_at: datetime


class JobTrackingUpdate(BaseModel):
    tracking_status: str = Field(pattern="^(new|saved|applied|interview|rejected)$")
    application_deadline: Optional[str] = Field(default=None, max_length=100)
    application_notes: Optional[str] = None

    @field_validator("application_deadline")
    @classmethod
    def validate_deadline(cls, value: Optional[str]) -> Optional[str]:
        if value is not None:
            date.fromisoformat(value)
        return value


class VerifyJobResponse(BaseModel):
    job_id: int
    vacancy_status: str
    direct_apply_url: Optional[str]
    checked_url: str
    verification_notes: str
    verified_at: datetime


class StatisticsResponse(BaseModel):
    total_jobs: int
    verified_open: int
    application_page_available: int
    status_uncertain: int
    closed_or_expired: int
    unverified: int
    by_work_mode: Dict[str, int]
    by_country: Dict[str, int]
    total_searches_run: int


class ScheduleConfigRequest(BaseModel):
    job_titles: List[str]
    mode: str = "pakistan_all"
    cron_hour: int = 20
    cron_minute: int = 0
    is_active: bool = True
