"""Scheduler module using APScheduler for local, zero-cost automated job searches and re-verification."""
import logging
import uuid
from datetime import datetime, timedelta
from sqlalchemy import or_
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from app.config import SCHEDULE_TIMEZONE, SCHEDULE_HOUR, SCHEDULE_MINUTE
from app.database import SessionLocal
from app.models import ScheduledConfig, Job, VerificationLog
from app.services.verification import VerificationService

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler(timezone=SCHEDULE_TIMEZONE)


async def run_daily_job_search():
    """Run all active saved search configurations, for explicit/manual use."""
    from app.services.discovery import DiscoveryEngine
    db = SessionLocal()
    try:
        active_configs = db.query(ScheduledConfig).filter(ScheduledConfig.is_active.is_(True)).all()
        if not active_configs:
            logger.info("No active scheduled search configurations found.")

        for cfg in active_configs:
            titles = [t.strip() for t in cfg.job_titles.split(",") if t.strip()]
            if not titles:
                continue

            task_id = f"sched-{uuid.uuid4().hex[:8]}"
            logger.info(f"Executing scheduled search {task_id} for {titles} [{cfg.mode}]")
            engine = DiscoveryEngine(db)
            await engine.execute_search(task_id, titles, cfg.mode, max_results_per_title=15)
            cfg.last_run_at = datetime.utcnow()
            db.commit()

        from app.services.notifications import send_daily_digest
        try:
            sent = await send_daily_digest(db)
            logger.info("Daily digest delivered for %s jobs", sent)
        except Exception:
            logger.exception("Daily job digest delivery failed")

    except Exception as e:
        logger.error(f"Scheduled search failed: {e}")
    finally:
        db.close()


async def run_vacancy_reverification():
    """Periodic re-verification of discovered open vacancies to catch closures/expirations."""
    db = SessionLocal()
    cutoff = datetime.utcnow() - timedelta(hours=24)
    try:
        active_jobs = db.query(Job).filter(
            Job.vacancy_status.in_(["VERIFIED OPEN", "APPLICATION PAGE AVAILABLE", "STATUS UNCERTAIN"]),
            or_(Job.last_verified_at.is_(None), Job.last_verified_at <= cutoff),
        ).order_by(Job.last_verified_at.asc().nullsfirst(), Job.id.asc()).limit(20).all()

        for job in active_jobs:
            verif_svc = VerificationService()
            target_url = job.direct_apply_url or job.original_vacancy_url
            try:
                res = await verif_svc.verify_url(target_url)
                job.vacancy_status = res["vacancy_status"]
                job.last_verified_at = res.get("verified_at") or datetime.utcnow()
                job.verification_notes = res.get("verification_notes")
                if res.get("direct_apply_url"):
                    job.direct_apply_url = res["direct_apply_url"]
                db.add(VerificationLog(
                    job_id=job.id,
                    checked_url=target_url,
                    http_status=res.get("http_status"),
                    status_result=job.vacancy_status,
                    reason=job.verification_notes,
                ))
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Could not reverify job %s", job.id)
            finally:
                await verif_svc.close()
    except Exception:
        db.rollback()
        logger.exception("Vacancy reverification batch failed")
    finally:
        db.close()


async def run_scheduled_config(config_id: int):
    """Execute one saved alert according to its own schedule."""
    from app.services.discovery import DiscoveryEngine

    db = SessionLocal()
    try:
        config = db.query(ScheduledConfig).filter(
            ScheduledConfig.id == config_id,
            ScheduledConfig.is_active.is_(True),
        ).first()
        if config is None:
            return
        titles = [title.strip() for title in config.job_titles.split(",") if title.strip()]
        if not titles:
            logger.warning("Saved alert %s has no job titles", config_id)
            return
        task_id = f"alert-{config_id}-{uuid.uuid4().hex[:8]}"
        await DiscoveryEngine(db).execute_search(task_id, titles, config.mode, max_results_per_title=15)
        config.last_run_at = datetime.utcnow()
        db.commit()
        from app.services.notifications import send_daily_digest
        await send_daily_digest(db)
    except Exception:
        db.rollback()
        logger.exception("Saved alert %s failed", config_id)
    finally:
        db.close()


def refresh_schedule(config_id: int) -> None:
    """Add, update, or remove one APScheduler job after alert changes."""
    if not scheduler.running:
        return
    db = SessionLocal()
    job_id = f"saved-search-{config_id}"
    try:
        config = db.query(ScheduledConfig).filter(ScheduledConfig.id == config_id).first()
        if config is None or not config.is_active:
            if scheduler.get_job(job_id):
                scheduler.remove_job(job_id)
            return
        scheduler.add_job(
            run_scheduled_config,
            CronTrigger(hour=config.cron_hour, minute=config.cron_minute, timezone=SCHEDULE_TIMEZONE),
            args=[config_id],
            id=job_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
    finally:
        db.close()


def _load_saved_schedules() -> None:
    db = SessionLocal()
    try:
        config_ids = [row[0] for row in db.query(ScheduledConfig.id).filter(ScheduledConfig.is_active.is_(True)).all()]
    finally:
        db.close()
    for config_id in config_ids:
        refresh_schedule(config_id)


async def _send_daily_digest() -> None:
    from app.services.notifications import send_daily_digest

    db = SessionLocal()
    try:
        await send_daily_digest(db)
    except Exception:
        logger.exception("Daily digest delivery failed")
    finally:
        db.close()


def start_scheduler():
    """Start saved alert schedules, a daily digest, and vacancy re-verification."""
    if not scheduler.running:
        # Keep digest delivery independent from saved search alert schedules.
        scheduler.add_job(
            _send_daily_digest,
            CronTrigger(hour=SCHEDULE_HOUR, minute=SCHEDULE_MINUTE, timezone=SCHEDULE_TIMEZONE),
            id="daily_digest",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        # Every 6 hours re-verify status
        scheduler.add_job(
            run_vacancy_reverification,
            CronTrigger(minute=0, hour="*/6", timezone=SCHEDULE_TIMEZONE),
            id="vacancy_reverification",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        scheduler.start()
        _load_saved_schedules()
        logger.info("APScheduler started. Daily digest scheduled at %02d:%02d %s", SCHEDULE_HOUR, SCHEDULE_MINUTE, SCHEDULE_TIMEZONE)


def stop_scheduler():
    """Gracefully shuts down scheduler."""
    if scheduler.running:
        scheduler.shutdown()
        logger.info("APScheduler stopped.")
