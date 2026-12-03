"""Scheduler tests use isolated SQLite data and fake vacancy responses."""
import asyncio
from datetime import datetime, timedelta

from app.database import Base, create_database_engine, create_session_factory
from app.models import Job, ScheduledConfig, VerificationLog
from app.scheduler import refresh_schedule, run_vacancy_reverification


def test_reverification_selects_oldest_due_jobs_and_records_each_attempt(monkeypatch):
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    db = session_factory()
    old_time = datetime.utcnow() - timedelta(days=2)
    try:
        db.add_all([
            Job(
                fingerprint=f"due-{index}", job_title="Data Analyst", company="Example",
                location="Lahore", country="Pakistan",
                original_vacancy_url=f"https://example.test/jobs/{index}",
                vacancy_status="VERIFIED OPEN", last_verified_at=old_time,
            )
            for index in range(22)
        ])
        db.commit()

        class FakeVerificationService:
            async def verify_url(self, url):
                return {
                    "vacancy_status": "VERIFIED OPEN",
                    "verified_at": datetime.utcnow(),
                    "http_status": 200,
                    "verification_notes": "Fake verification response",
                }

            async def close(self):
                return None

        monkeypatch.setattr("app.scheduler.SessionLocal", session_factory)
        monkeypatch.setattr("app.scheduler.VerificationService", FakeVerificationService)

        asyncio.run(run_vacancy_reverification())
        assert db.query(VerificationLog).count() == 20

        asyncio.run(run_vacancy_reverification())
        assert db.query(VerificationLog).count() == 22
        assert db.query(Job).filter(Job.last_verified_at == old_time).count() == 0
    finally:
        db.close()
        engine.dispose()


def test_saved_alert_refresh_registers_and_removes_its_cron_job(monkeypatch, tmp_path):
    db_path = tmp_path / "saved-alerts.sqlite3"
    engine = create_database_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    db = session_factory()
    config = ScheduledConfig(job_titles="Data Analyst", mode="pakistan_all", cron_hour=8, cron_minute=30)
    db.add(config)
    db.commit()
    config_id = config.id
    db.close()

    class FakeScheduler:
        running = True

        def __init__(self):
            self.jobs = {}

        def add_job(self, function, trigger, args, id, **kwargs):
            self.jobs[id] = {"function": function, "trigger": trigger, "args": args}

        def get_job(self, job_id):
            return self.jobs.get(job_id)

        def remove_job(self, job_id):
            self.jobs.pop(job_id, None)

    fake_scheduler = FakeScheduler()
    monkeypatch.setattr("app.scheduler.scheduler", fake_scheduler)
    monkeypatch.setattr("app.scheduler.SessionLocal", session_factory)
    try:
        refresh_schedule(config_id)
        job_id = f"saved-search-{config_id}"
        assert fake_scheduler.jobs[job_id]["args"] == [config_id]

        db = session_factory()
        db.query(ScheduledConfig).filter(ScheduledConfig.id == config_id).update({"is_active": False})
        db.commit()
        db.close()
        refresh_schedule(config_id)
        assert job_id not in fake_scheduler.jobs
    finally:
        engine.dispose()
