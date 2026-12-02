"""Scheduler module using APScheduler for local, zero-cost automated job searches and re-verification."""
import logging
import uuid
from datetime import datetime
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from app.config import SCHEDULE_TIMEZONE, SCHEDULE_HOUR, SCHEDULE_MINUTE
from app.database import SessionLocal
from app.models import ScheduledConfig, Job
from app.services.verification import VerificationService

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler(timezone=SCHEDULE_TIMEZONE)


async def run_daily_job_search():
    """Daily automated job search job."""
    from app.services.discovery import DiscoveryEngine
    db = SessionLocal()
    try:
        active_configs = db.query(ScheduledConfig).filter(ScheduledConfig.is_active == True).all()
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
    verif_svc = VerificationService()
    try:
        # Check vacancies that haven't been verified in the last 24 hours
        active_jobs = db.query(Job).filter(
            Job.vacancy_status.in_(["VERIFIED OPEN", "APPLICATION PAGE AVAILABLE", "STATUS UNCERTAIN"])
        ).limit(20).all()

        for job in active_jobs:
            target_url = job.direct_apply_url or job.original_vacancy_url
            res = await verif_svc.verify_url(target_url)
            job.vacancy_status = res["vacancy_status"]
            job.last_verified_at = datetime.utcnow()
            job.verification_notes = res.get("verification_notes")
            db.commit()
    except Exception as e:
        logger.error(f"Reverification job failed: {e}")
    finally:
        await verif_svc.close()
        db.close()


def start_scheduler():
    """Starts APScheduler with daily 8:00 PM PKT trigger and periodic re-verification."""
    if not scheduler.running:
        # 8:00 PM PKT daily
        scheduler.add_job(
            run_daily_job_search,
            CronTrigger(hour=SCHEDULE_HOUR, minute=SCHEDULE_MINUTE, timezone=SCHEDULE_TIMEZONE),
            id="daily_job_search",
            replace_existing=True,
        )
        # Every 6 hours re-verify status
        scheduler.add_job(
            run_vacancy_reverification,
            CronTrigger(minute=0, hour="*/6", timezone=SCHEDULE_TIMEZONE),
            id="vacancy_reverification",
            replace_existing=True,
        )
        scheduler.start()
        logger.info(f"APScheduler started. Daily search scheduled at {SCHEDULE_HOUR}:{SCHEDULE_MINUTE:02d} {SCHEDULE_TIMEZONE}")


def stop_scheduler():
    """Gracefully shuts down scheduler."""
    if scheduler.running:
        scheduler.shutdown()
        logger.info("APScheduler stopped.")
