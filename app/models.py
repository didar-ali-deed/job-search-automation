"""SQLAlchemy models for Job, SearchTask, SearchHistory, and VerificationLog."""
import datetime
from datetime import date
from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean, ForeignKey, Index
from sqlalchemy.orm import relationship
from app.database import Base


class SearchTask(Base):
    """Tracks a search execution task initiated via API, CLI, or Scheduler."""
    __tablename__ = "search_tasks"

    id = Column(String(64), primary_key=True)
    job_titles = Column(Text, nullable=False)  # JSON or comma-separated
    mode = Column(String(50), nullable=False)
    status = Column(String(30), default="PENDING")  # PENDING, RUNNING, COMPLETED, FAILED
    total_found = Column(Integer, default=0)
    verified_open_count = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    query_text = Column(Text, nullable=True)
    filters_json = Column(Text, nullable=True)
    ai_used = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    jobs = relationship("Job", back_populates="search_task")


class Job(Base):
    """Stores vacancies discovered across all search modes."""
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    fingerprint = Column(String(128), unique=True, index=True, nullable=False)
    
    # Core fields
    job_title = Column(String(255), nullable=False, index=True)
    company = Column(String(255), nullable=False, index=True)
    location = Column(String(255), nullable=False)
    country = Column(String(100), nullable=False)
    work_mode = Column(String(50), default="Onsite")  # Onsite, Hybrid, Remote
    employment_type = Column(String(100), nullable=True)
    experience_level = Column(String(50), nullable=True)
    salary_min = Column(Integer, nullable=True)
    salary_max = Column(Integer, nullable=True)
    salary_currency = Column(String(10), nullable=True)
    required_skills = Column(Text, nullable=True)

    # Links
    original_vacancy_url = Column(Text, nullable=False)
    official_career_url = Column(Text, nullable=True)
    direct_apply_url = Column(Text, nullable=True)
    source_domain = Column(String(255), nullable=True)
    
    # Description and Snippet
    description = Column(Text, nullable=True)
    relevance_score = Column(Integer, nullable=False, default=0)
    score_breakdown = Column(Text, nullable=False, default="{}")
    job_track = Column(String(40), nullable=False, default="other")
    
    # Verification details
    # Statuses: VERIFIED OPEN, APPLICATION PAGE AVAILABLE, STATUS UNCERTAIN, EXPIRED, CLOSED, UNVERIFIED
    vacancy_status = Column(String(50), default="UNVERIFIED", index=True)
    verification_notes = Column(Text, nullable=True)
    last_verified_at = Column(DateTime, nullable=True)

    # Visa sponsorship (Overseas mode)
    # Values: Confirmed, Mentioned but unclear, Not mentioned, Not offered
    visa_sponsorship = Column(String(50), default="Not mentioned")

    # Metadata
    publication_date = Column(String(100), nullable=True)
    application_deadline = Column(String(100), nullable=True)
    tracking_status = Column(String(20), nullable=False, default="new", index=True)
    application_notes = Column(Text, nullable=True)
    last_shown_at = Column(DateTime, nullable=True)
    is_bookmarked = Column(Boolean, default=False)
    search_task_id = Column(String(64), ForeignKey("search_tasks.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    search_task = relationship("SearchTask", back_populates="jobs")
    verifications = relationship("VerificationLog", back_populates="job", cascade="all, delete-orphan")

    @property
    def closing_soon(self) -> bool:
        """Whether an ISO-format deadline falls within the next seven days."""
        if not self.application_deadline:
            return False
        try:
            deadline = date.fromisoformat(self.application_deadline[:10])
        except ValueError:
            return False
        days_remaining = (deadline - date.today()).days
        return 0 <= days_remaining <= 7


class VerificationLog(Base):
    """Historical audit of verification attempts for a vacancy."""
    __tablename__ = "verification_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=False)
    checked_url = Column(Text, nullable=False)
    http_status = Column(Integer, nullable=True)
    status_result = Column(String(50), nullable=False)
    reason = Column(Text, nullable=True)
    verified_at = Column(DateTime, default=datetime.datetime.utcnow)

    job = relationship("Job", back_populates="verifications")


class ScheduledConfig(Base):
    """Stores schedule settings for automated runs."""
    __tablename__ = "scheduled_configs"

    id = Column(Integer, primary_key=True)
    job_titles = Column(Text, nullable=False)
    mode = Column(String(50), default="pakistan_all")
    is_active = Column(Boolean, default=True)
    cron_hour = Column(Integer, default=20)
    cron_minute = Column(Integer, default=0)
    last_run_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
