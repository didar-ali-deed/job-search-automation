"""Search API Router for triggering searches and monitoring status."""
import uuid
import logging
from datetime import datetime
from typing import List
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session

from app.database import get_db, SessionLocal
from app.config import SEARCH_MODE_DETAILS, VALID_SEARCH_MODES
from app.schemas import SearchRequest, SearchOptionItem, SearchTaskResponse
from app.models import SearchTask
from app.services.discovery import DiscoveryEngine

router = APIRouter(prefix="/api/search", tags=["Search"])
logger = logging.getLogger(__name__)


async def background_search_runner(task_id: str, job_titles: List[str], mode: str, max_results: int):
    """Runs search in background thread/task without blocking HTTP response."""
    db = SessionLocal()
    try:
        engine = DiscoveryEngine(db)
        await engine.execute_search(
            task_id=task_id,
            job_titles=job_titles,
            mode=mode,
            max_results_per_title=max_results
        )
    except Exception as exc:
        logger.exception("Background search %s failed unexpectedly", task_id)
        db.rollback()
        task = db.query(SearchTask).filter(SearchTask.id == task_id).first()
        if task is not None:
            task.status = "FAILED"
            task.error_message = str(exc)[:2000]
            task.completed_at = datetime.utcnow()
            db.commit()
    finally:
        db.close()


@router.get("/options", response_model=List[SearchOptionItem])
def get_search_options():
    """Return the four primary search modes."""
    return [
        SearchOptionItem(
            mode=mode_key,
            title=details["title"],
            description=details["description"],
            country=details["country"]
        )
        for mode_key, details in SEARCH_MODE_DETAILS.items()
    ]


@router.post("", response_model=SearchTaskResponse)
def start_search(
    req: SearchRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """Accept dynamic job titles and selected search mode, then launch asynchronous search."""
    if req.mode not in VALID_SEARCH_MODES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid search mode '{req.mode}'. Choose from: {', '.join(VALID_SEARCH_MODES)}"
        )

    clean_titles = [t.strip() for t in req.job_titles if t.strip()]
    if not clean_titles:
        raise HTTPException(status_code=400, detail="At least one valid job title must be provided.")

    task_id = f"task-{uuid.uuid4().hex[:12]}"
    task = SearchTask(
        id=task_id,
        job_titles=",".join(clean_titles),
        mode=req.mode,
        status="PENDING",
        total_found=0,
        verified_open_count=0
    )
    try:
        db.add(task)
        db.commit()
        db.refresh(task)
    except Exception:
        db.rollback()
        logger.exception("Could not persist search task")
        raise HTTPException(status_code=500, detail="Could not create search task")

    background_tasks.add_task(
        background_search_runner,
        task_id=task_id,
        job_titles=clean_titles,
        mode=req.mode,
        max_results=req.max_results_per_title
    )

    return SearchTaskResponse(
        id=task.id,
        job_titles=clean_titles,
        mode=task.mode,
        status=task.status,
        total_found=task.total_found,
        verified_open_count=task.verified_open_count,
        error_message=task.error_message,
        created_at=task.created_at,
        completed_at=task.completed_at
    )


@router.get("/{search_id}", response_model=SearchTaskResponse)
def get_search_task(search_id: str, db: Session = Depends(get_db)):
    """Retrieve search task status, discovered count, and completion state."""
    task = db.query(SearchTask).filter(SearchTask.id == search_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Search task not found")

    titles = [t.strip() for t in task.job_titles.split(",") if t.strip()]
    return SearchTaskResponse(
        id=task.id,
        job_titles=titles,
        mode=task.mode,
        status=task.status,
        total_found=task.total_found,
        verified_open_count=task.verified_open_count,
        error_message=task.error_message,
        created_at=task.created_at,
        completed_at=task.completed_at
    )
