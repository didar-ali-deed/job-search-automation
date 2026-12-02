"""Digest delivery tests use an in-memory SQLite database and a fake notifier."""
import asyncio

from app.database import Base, create_database_engine, create_session_factory
from app.models import Job
from app.services.notifications import send_daily_digest


class FakeNotifier:
    def __init__(self, fail=False):
        self.messages = []
        self.fail = fail

    async def send(self, message):
        self.messages.append(message)
        if self.fail:
            raise RuntimeError("delivery failed")


def _session():
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine, create_session_factory(engine)()


def test_digest_marks_jobs_shown_after_successful_delivery():
    engine, db = _session()
    try:
        job = Job(
            fingerprint="digest-test", job_title="Data Analyst", company="Example",
            location="Lahore", country="Pakistan", original_vacancy_url="https://example.test/job",
            vacancy_status="VERIFIED OPEN", relevance_score=70,
        )
        db.add(job)
        db.commit()
        notifier = FakeNotifier()

        sent = asyncio.run(send_daily_digest(db, notifier))

        assert sent == 1
        assert "Data Analyst" in notifier.messages[0]
        assert job.last_shown_at is not None
    finally:
        db.close()
        engine.dispose()


def test_digest_does_not_mark_job_when_delivery_fails():
    engine, db = _session()
    try:
        job = Job(
            fingerprint="digest-fail-test", job_title="Data Analyst", company="Example",
            location="Lahore", country="Pakistan", original_vacancy_url="https://example.test/job",
            vacancy_status="VERIFIED OPEN", relevance_score=70,
        )
        db.add(job)
        db.commit()

        try:
            asyncio.run(send_daily_digest(db, FakeNotifier(fail=True)))
        except RuntimeError:
            pass
        else:
            raise AssertionError("delivery failure should propagate")

        assert job.last_shown_at is None
    finally:
        db.close()
        engine.dispose()
