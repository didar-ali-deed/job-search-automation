"""Jobs API Router for retrieving, filtering, and re-verifying discovered vacancies."""
from typing import List, Optional
from datetime import datetime, date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import asc, desc

from app.database import get_db
from app.models import Job, SearchTask, VerificationLog
from app.schemas import JobResponse, JobTrackingUpdate, VerifyJobResponse
from app.services.verification import VerificationService

router = APIRouter(prefix="/api/jobs", tags=["Jobs"])


@router.get("", response_model=List[JobResponse])
def get_jobs(
    mode: Optional[str] = None,
    status: Optional[str] = None,
    work_mode: Optional[str] = None,
    search: Optional[str] = None,
    location: Optional[str] = None,
    city: Optional[str] = None,
    experience_level: Optional[str] = None,
    employment_type: Optional[str] = None,
    minimum_salary: Optional[int] = Query(default=None, ge=0),
    maximum_salary: Optional[int] = Query(default=None, ge=0),
    salary_currency: Optional[str] = Query(default=None, min_length=3, max_length=10),
    posted_after: Optional[date] = None,
    posted_before: Optional[date] = None,
    required_skills: Optional[List[str]] = Query(default=None),
    company: Optional[str] = None,
    active_only: bool = False,
    bookmarked_only: bool = False,
    sort_by: str = Query(default="relevance", pattern="^(relevance|date|title|company)$"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    unseen_only: bool = False,
    db: Session = Depends(get_db)
):
    """Retrieve discovered vacancies with sorting:
    1. Verified open vacancies first.
    2. Newest vacancies.
    """
    query = db.query(Job)
    if unseen_only:
        query = query.filter(Job.last_shown_at.is_(None))
    if bookmarked_only:
        query = query.filter(Job.is_bookmarked.is_(True))

    if mode:
        query = query.filter(Job.search_task.has(SearchTask.mode == mode))
    if active_only:
        query = query.filter(Job.vacancy_status.in_(["VERIFIED OPEN", "APPLICATION PAGE AVAILABLE"]))
    if status:
        query = query.filter(Job.vacancy_status == status)
    if work_mode:
        query = query.filter(Job.work_mode.ilike(f"%{work_mode}%"))
    if search:
        search_fmt = f"%{search}%"
        query = query.filter(
            (Job.job_title.ilike(search_fmt)) |
            (Job.company.ilike(search_fmt)) |
            (Job.location.ilike(search_fmt))
        )
    if location:
        query = query.filter(Job.location.ilike(f"%{location.strip()}%"))
    if city:
        query = query.filter(Job.location.ilike(f"%{city.strip()}%"))
    if company:
        query = query.filter(Job.company.ilike(f"%{company.strip()}%"))
    if experience_level:
        query = query.filter(Job.experience_level.ilike(experience_level.strip()))
    if employment_type:
        query = query.filter(Job.employment_type.ilike(f"%{employment_type.strip()}%"))
    if minimum_salary is not None or maximum_salary is not None:
        if not salary_currency:
            raise HTTPException(status_code=422, detail="salary_currency is required when filtering by salary")
        if minimum_salary is not None and maximum_salary is not None and minimum_salary > maximum_salary:
            raise HTTPException(status_code=422, detail="minimum_salary cannot exceed maximum_salary")
        query = query.filter(Job.salary_currency.ilike(salary_currency.strip()))
        if minimum_salary is not None:
            query = query.filter(Job.salary_max >= minimum_salary)
        if maximum_salary is not None:
            query = query.filter(Job.salary_min <= maximum_salary)
    if posted_after:
        query = query.filter(Job.publication_date >= posted_after.isoformat())
    if posted_before:
        query = query.filter(Job.publication_date <= posted_before.isoformat())
    if required_skills:
        for skill in required_skills:
            clean_skill = skill.strip()
            if clean_skill:
                query = query.filter(Job.required_skills.ilike(f"%{clean_skill}%"))
    sort_column = {
        "relevance": Job.relevance_score,
        "date": Job.created_at,
        "title": Job.job_title,
        "company": Job.company,
    }[sort_by]
    sort_expression = desc(sort_column) if sort_order == "desc" else asc(sort_column)
    jobs = query.order_by(
        (Job.vacancy_status == "VERIFIED OPEN").desc(),
        (Job.vacancy_status == "APPLICATION PAGE AVAILABLE").desc(),
        sort_expression,
        Job.id.asc(),
    ).offset(offset).limit(limit).all()

    return jobs


@router.patch("/{job_id}/tracking", response_model=JobResponse)
def update_job_tracking(job_id: int, update: JobTrackingUpdate, db: Session = Depends(get_db)):
    """Update application state, deadline, and personal notes for a job."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job vacancy not found")
    job.tracking_status = update.tracking_status
    job.application_deadline = update.application_deadline
    job.application_notes = update.application_notes
    db.commit()
    db.refresh(job)
    return job


@router.post("/{job_id}/shown")
def mark_job_shown(job_id: int, db: Session = Depends(get_db)):
    """Record that a job has been presented to the user."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job vacancy not found")
    job.last_shown_at = datetime.utcnow()
    db.commit()
    return {"id": job.id, "last_shown_at": job.last_shown_at}


@router.get("/{job_id}", response_model=JobResponse)
def get_job_detail(job_id: int, db: Session = Depends(get_db)):
    """Retrieve complete vacancy details."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job vacancy not found")
    return job


@router.post("/{job_id}/verify", response_model=VerifyJobResponse)
async def verify_job(job_id: int, db: Session = Depends(get_db)):
    """Recheck vacancy availability and direct application link."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job vacancy not found")

    target_url = job.direct_apply_url or job.original_vacancy_url
    svc = VerificationService()
    try:
        res = await svc.verify_url(target_url)
        job.vacancy_status = res["vacancy_status"]
        if res.get("direct_apply_url"):
            job.direct_apply_url = res["direct_apply_url"]
        job.last_verified_at = res["verified_at"]
        job.verification_notes = res.get("verification_notes")

        # Add to audit log
        log = VerificationLog(
            job_id=job.id,
            checked_url=target_url,
            http_status=res.get("http_status"),
            status_result=res["vacancy_status"],
            reason=res.get("verification_notes")
        )
        db.add(log)
        db.commit()

        return VerifyJobResponse(
            job_id=job.id,
            vacancy_status=job.vacancy_status,
            direct_apply_url=job.direct_apply_url,
            checked_url=target_url,
            verification_notes=job.verification_notes or "",
            verified_at=job.last_verified_at
        )
    finally:
        await svc.close()


@router.post("/{job_id}/bookmark")
def toggle_bookmark(job_id: int, db: Session = Depends(get_db)):
    """Toggle bookmark on a job vacancy."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    job.is_bookmarked = not job.is_bookmarked
    db.commit()
    return {"id": job.id, "is_bookmarked": job.is_bookmarked}
