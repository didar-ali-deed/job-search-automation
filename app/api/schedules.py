"""Local saved-search alert configuration endpoints."""
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ScheduledConfig
from app.schemas import ScheduleConfigRequest, ScheduleConfigResponse
from app.scheduler import refresh_schedule

router = APIRouter(prefix="/api/schedules", tags=["Saved searches"])


def _response(config: ScheduledConfig) -> ScheduleConfigResponse:
    titles = [title.strip() for title in config.job_titles.split(",") if title.strip()]
    return ScheduleConfigResponse(
        id=config.id,
        job_titles=titles,
        mode=config.mode,
        cron_hour=config.cron_hour,
        cron_minute=config.cron_minute,
        is_active=config.is_active,
    )


@router.get("", response_model=List[ScheduleConfigResponse])
def list_schedules(db: Session = Depends(get_db)) -> List[ScheduleConfigResponse]:
    configs = db.query(ScheduledConfig).order_by(ScheduledConfig.id.asc()).all()
    return [_response(config) for config in configs]


@router.post("", response_model=ScheduleConfigResponse, status_code=201)
def create_schedule(req: ScheduleConfigRequest, db: Session = Depends(get_db)) -> ScheduleConfigResponse:
    titles = [title.strip() for title in req.job_titles if title.strip()]
    if not titles:
        raise HTTPException(status_code=422, detail="At least one non-empty title is required")
    config = ScheduledConfig(
        job_titles=",".join(titles),
        mode=req.mode,
        cron_hour=req.cron_hour,
        cron_minute=req.cron_minute,
        is_active=req.is_active,
    )
    try:
        db.add(config)
        db.commit()
        db.refresh(config)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not save job alert") from exc
    refresh_schedule(config.id)
    return _response(config)


@router.put("/{schedule_id}", response_model=ScheduleConfigResponse)
def update_schedule(
    schedule_id: int, req: ScheduleConfigRequest, db: Session = Depends(get_db)
) -> ScheduleConfigResponse:
    config = db.query(ScheduledConfig).filter(ScheduledConfig.id == schedule_id).first()
    if config is None:
        raise HTTPException(status_code=404, detail="Saved search alert not found")
    titles = [title.strip() for title in req.job_titles if title.strip()]
    if not titles:
        raise HTTPException(status_code=422, detail="At least one non-empty title is required")
    config.job_titles = ",".join(titles)
    config.mode = req.mode
    config.cron_hour = req.cron_hour
    config.cron_minute = req.cron_minute
    config.is_active = req.is_active
    try:
        db.commit()
        db.refresh(config)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not update job alert") from exc
    refresh_schedule(config.id)
    return _response(config)


@router.delete("/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: int, db: Session = Depends(get_db)) -> None:
    config = db.query(ScheduledConfig).filter(ScheduledConfig.id == schedule_id).first()
    if config is None:
        raise HTTPException(status_code=404, detail="Saved search alert not found")
    try:
        db.delete(config)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not delete job alert") from exc
    refresh_schedule(schedule_id)
