"""Cost-free notification backends and unseen-match digest delivery."""
from datetime import datetime
from typing import Protocol

import httpx
from sqlalchemy.orm import Session

from app.config import DIGEST_TOP_N, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from app.models import Job


class Notifier(Protocol):
    async def send(self, message: str) -> None: ...


class TelegramNotifier:
    """Send plain-text messages through the configured Telegram bot."""

    def __init__(self, token: str, chat_id: str) -> None:
        self.token = token
        self.chat_id = chat_id

    async def send(self, message: str) -> None:
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(url, json={"chat_id": self.chat_id, "text": message})
            response.raise_for_status()
            if not response.json().get("ok"):
                raise RuntimeError("Telegram rejected the digest message")


def format_digest(jobs: list[Job]) -> str:
    """Format the selected matches without guessing missing job details."""
    blocks = ["Daily job matches"]
    for job in jobs:
        deadline = job.application_deadline or "Not listed"
        apply_url = job.direct_apply_url or job.original_vacancy_url
        blocks.append(
            f"{job.job_title} — {job.company}\n"
            f"{job.location} | Score: {job.relevance_score} | Deadline: {deadline}\n{apply_url}"
        )
    return "\n\n".join(blocks)


async def send_daily_digest(db: Session, notifier: Notifier | None = None) -> int:
    """Send top unseen active matches and mark them shown only after delivery."""
    selected_notifier = notifier
    if selected_notifier is None:
        if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
            return 0
        selected_notifier = TelegramNotifier(TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)

    jobs = db.query(Job).filter(
        Job.last_shown_at.is_(None),
        Job.tracking_status.in_(["new", "saved"]),
        Job.vacancy_status.in_(["VERIFIED OPEN", "APPLICATION PAGE AVAILABLE"]),
        Job.relevance_score > 0,
    ).order_by(Job.relevance_score.desc(), Job.created_at.desc()).limit(DIGEST_TOP_N).all()
    if not jobs:
        return 0

    delivered = 0
    for job in jobs:
        await selected_notifier.send(format_digest([job]))
        job.last_shown_at = datetime.utcnow()
        db.commit()
        delivered += 1
    return delivered
