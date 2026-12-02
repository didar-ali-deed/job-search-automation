"""Argument-driven job search CLI and FastAPI server launcher."""
import argparse
import asyncio
import csv
import logging
import sys
import uuid
from datetime import date, datetime, time
from pathlib import Path
from typing import Sequence

from rich.console import Console
from rich.table import Table

from app.config import APP_HOST, APP_PORT, MODE_PAKISTAN_ALL, VALID_SEARCH_MODES
from app.database import SessionLocal, init_db
from app.models import Job, SearchTask
from app.services.discovery import DiscoveryEngine

console = Console()
EXPORT_FIELDS = (
    "job_title", "company", "location", "country", "work_mode", "relevance_score",
    "job_track", "vacancy_status", "application_deadline", "original_vacancy_url",
    "direct_apply_url", "tracking_status",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Find and track relevant job postings.")
    parser.add_argument("--server", action="store_true", help="Start the FastAPI dashboard")
    parser.add_argument("--all", action="store_true", help="Start server mode (CLI runs separately)")
    parser.add_argument("--title", action="append", help="Target job title; repeat or comma-separate")
    parser.add_argument("--mode", choices=VALID_SEARCH_MODES, default=MODE_PAKISTAN_ALL)
    parser.add_argument("--dry-run", action="store_true", help="Print planned queries without searching")
    parser.add_argument("--source", choices=("duckduckgo", "bing", "google"), help="Use one search provider")
    parser.add_argument("--limit", type=int, default=10, help="Maximum postings per title (1–100)")
    parser.add_argument("--since", type=date.fromisoformat, help="Only report jobs created on/after YYYY-MM-DD")
    parser.add_argument("--stats", "--report", action="store_true", help="Show saved-job statistics")
    parser.add_argument("--export", choices=("csv", "xlsx"), help="Export the current report")
    parser.add_argument("--output", type=Path, help="Export path; defaults to jobs.<format>")
    parser.add_argument("--unseen-only", action="store_true", help="Only report jobs not shown before")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    return parser


def _titles(values: Sequence[str] | None) -> list[str]:
    return [part.strip() for value in (values or []) for part in value.split(",") if part.strip()]


def _job_query(db, since: date | None, unseen_only: bool):
    query = db.query(Job)
    if since:
        start = datetime.combine(since, time.min)
        query = query.filter(Job.created_at >= start)
    if unseen_only:
        query = query.filter(Job.last_shown_at.is_(None))
    return query.order_by(Job.relevance_score.desc(), Job.created_at.desc())


def _display_jobs(jobs: Sequence[Job]) -> None:
    table = Table(title="Job matches", show_lines=True)
    for column in ("Score", "Title", "Company", "Location", "Deadline", "Status", "Apply"):
        table.add_column(column, overflow="fold")
    for job in jobs:
        table.add_row(
            str(job.relevance_score), job.job_title, job.company, job.location,
            job.application_deadline or "—", job.vacancy_status,
            job.direct_apply_url or job.original_vacancy_url,
        )
    console.print(table)


def _mark_shown(db, jobs: Sequence[Job]) -> None:
    """Persist presentation state after a report or search result is displayed."""
    shown_at = datetime.utcnow()
    for job in jobs:
        job.last_shown_at = shown_at
    db.commit()


def _export_jobs(jobs: Sequence[Job], path: Path, export_format: str) -> None:
    rows = [{field: getattr(job, field) for field in EXPORT_FIELDS} for job in jobs]
    if export_format == "csv":
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=EXPORT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        return

    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Jobs"
    sheet.append(list(EXPORT_FIELDS))
    for row in rows:
        sheet.append([row[field] for field in EXPORT_FIELDS])
    workbook.save(path)


def _show_stats(db) -> None:
    total = db.query(Job).count()
    new = db.query(Job).filter(Job.tracking_status == "new").count()
    applied = db.query(Job).filter(Job.tracking_status == "applied").count()
    completed_searches = db.query(SearchTask).filter(SearchTask.status == "COMPLETED").count()
    console.print(f"Jobs: {total} | New: {new} | Applied: {applied} | Completed searches: {completed_searches}")


async def run_search(titles: list[str], mode: str, limit: int, source: str | None) -> None:
    init_db()
    db = SessionLocal()
    try:
        task = await DiscoveryEngine(db).execute_search(
            f"cli-{uuid.uuid4().hex[:12]}", titles, mode,
            max_results_per_title=limit, source=source,
        )
        console.print(f"Search {task.status.lower()}: found {task.total_found} new matches.")
        jobs = db.query(Job).filter(Job.search_task_id == task.id).order_by(Job.relevance_score.desc()).all()
        _display_jobs(jobs)
        _mark_shown(db, jobs)
    finally:
        db.close()


def run_server() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host=APP_HOST, port=APP_PORT, reload=False)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)
    if not 1 <= args.limit <= 100:
        raise SystemExit("--limit must be between 1 and 100")
    if args.server or args.all:
        run_server()
        return 0

    titles = _titles(args.title)
    if args.stats or args.export or args.since or args.unseen_only:
        init_db()
        db = SessionLocal()
        try:
            if args.stats:
                _show_stats(db)
            if args.export or args.since or args.unseen_only:
                jobs = _job_query(db, args.since, args.unseen_only).all()
                if args.export:
                    path = args.output or Path(f"jobs.{args.export}")
                    _export_jobs(jobs, path, args.export)
                    _mark_shown(db, jobs)
                    console.print(f"Exported {len(jobs)} jobs to {path}")
                else:
                    _display_jobs(jobs)
                    _mark_shown(db, jobs)
        finally:
            db.close()
        return 0

    if not titles:
        raw = input("Job titles, comma-separated: ").strip()
        titles = _titles([raw])
    if not titles:
        raise SystemExit("Provide at least one --title")

    if args.dry_run:
        from app.database import SessionLocal

        db = SessionLocal()
        engine = DiscoveryEngine(db)
        try:
            for title in titles:
                console.print(f"[bold]{title}[/bold]")
                for query in engine.generate_search_queries(title, args.mode)[:4]:
                    console.print(f" • {query}")
        finally:
            asyncio.run(engine.close())
            db.close()
        return 0

    asyncio.run(run_search(titles, args.mode, args.limit, args.source))
    return 0


if __name__ == "__main__":
    sys.exit(main())
