"""Scheduler tests use isolated SQLite data and fake vacancy responses."""
import asyncio
from datetime import datetime, timedelta

from app.database import Base, create_database_engine, create_session_factory
from app.models import Job, VerificationLog
from app.scheduler import run_vacancy_reverification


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
