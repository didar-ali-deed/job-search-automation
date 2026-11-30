"""Zero-Cost Job Search Automation CLI & Server Runner.

Usage:
  python run.py             # Interactive CLI mode
  python run.py --server    # Launch FastAPI Server
  python run.py --all       # Launch Server + Interactive CLI
"""
import sys
import os
import asyncio
import uuid
from typing import List
from rich.console import Console
from rich.table import Table
from rich.prompt import Prompt

# Add root directory to python path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from app.config import (
    MODE_PAKISTAN_ALL,
    MODE_REMOTE_PAKISTAN,
    MODE_OVERSEAS,
    MODE_PAKISTAN_ONSITE,
    SEARCH_MODE_DETAILS,
    APP_HOST,
    APP_PORT
)
from app.database import init_db, SessionLocal
from app.services.discovery import DiscoveryEngine
from app.models import Job

console = Console()


def display_results_table(jobs: List[Job]):
    """Renders the required clean search results table in the terminal."""
    if not jobs:
        console.print("\n[yellow]No jobs matching the criteria were found.[/yellow]\n")
        return

    table = Table(title="[bold green]Search Results — Discovered Vacancies[/bold green]", show_lines=True)
    table.add_column("Job Title", style="cyan", no_wrap=False)
    table.add_column("Company", style="magenta")
    table.add_column("Location", style="yellow")
    table.add_column("Work Mode", style="blue")
    table.add_column("Status", style="bold")
    table.add_column("Visa / Relocation", style="dim")
    table.add_column("Official Vacancy URL", style="underline")
    table.add_column("Direct Apply URL", style="bold underline green")

    for j in jobs:
        status_color = "green" if j.vacancy_status in ("VERIFIED OPEN", "APPLICATION PAGE AVAILABLE") else "red" if j.vacancy_status in ("CLOSED", "EXPIRED") else "yellow"
        table.add_row(
            j.job_title,
            j.company,
            j.location,
            j.work_mode,
            f"[{status_color}]{j.vacancy_status}[/{status_color}]",
            j.visa_sponsorship or "Not mentioned",
            j.original_vacancy_url,
            j.direct_apply_url or "[dim]Not directly exposed[/dim]"
        )

    console.print(table)


async def run_cli_search():
    """Interactive CLI meeting all mandatory requirements."""
    init_db()

    console.print("\n[bold cyan]===========================================================[/bold cyan]")
    console.print("[bold cyan]       ZERO-COST INTELLIGENT JOB SEARCH AUTOMATION         [/bold cyan]")
    console.print("[dim]   Direct Career Pages • Verified Open Status • Zero-Paid APIs[/dim]")
    console.print("[bold cyan]===========================================================[/bold cyan]\n")

    # Dynamic Job Title Input
    n = input("Enter job title(s), separated by commas: ").strip()
    job_titles = [title.strip() for title in n.split(",") if title.strip()]

    if not job_titles:
        console.print("[red]Error: You must enter at least one job title.[/red]")
        return

    console.print(f"\n[green]Searching for target roles:[/green] {', '.join(job_titles)}")

    console.print("\n[bold]Select Job Search Option:[/bold]")
    console.print("  [1] OPTION 1: PAKISTAN — ALL CITIES (Punjab, Sindh, KPK, Balochistan, GB, AJK)")
    console.print("  [2] OPTION 2: REMOTE — PAKISTAN-ELIGIBLE ONLY (Worldwide / EMEA / Asia)")
    console.print("  [3] OPTION 3: OVERSEAS — RELOCATION OPPORTUNITIES (UAE, Saudi, Qatar, Kuwait, etc.)")
    console.print("  [4] OPTION 4: PAKISTAN — STRICTLY ONSITE (No Remote / Hybrid)")

    mode_choice = input("\nEnter choice [1-4] (default: 1): ").strip()
    mode_map = {
        "1": MODE_PAKISTAN_ALL,
        "2": MODE_REMOTE_PAKISTAN,
        "3": MODE_OVERSEAS,
        "4": MODE_PAKISTAN_ONSITE,
    }
    mode = mode_map.get(mode_choice, MODE_PAKISTAN_ALL)
    mode_title = SEARCH_MODE_DETAILS[mode]["title"]

    console.print(f"\n[bold blue]Selected Mode:[/bold blue] {mode_title}")
    console.print("[yellow]Browsing official career portals and verifying live vacancies... Please wait...[/yellow]\n")

    task_id = f"cli-{uuid.uuid4().hex[:8]}"
    db = SessionLocal()
    try:
        engine = DiscoveryEngine(db)
        task = await engine.execute_search(task_id, job_titles, mode, max_results_per_title=10)

        # Retrieve discovered jobs for this task
        jobs = db.query(Job).filter(Job.search_task_id == task.id).order_by(
            (Job.vacancy_status == "VERIFIED OPEN").desc(),
            (Job.vacancy_status == "APPLICATION PAGE AVAILABLE").desc()
        ).all()

        console.print(f"\n[bold green]Search Complete![/bold green] Found {task.total_found} vacancies ({task.verified_open_count} verified open / application page available).")
        display_results_table(jobs)

    finally:
        db.close()


def run_server():
    """Starts the FastAPI Uvicorn Server."""
    import uvicorn
    console.print(f"[bold green]Starting FastAPI server at http://{APP_HOST}:{APP_PORT}[/bold green]")
    uvicorn.run("app.main:app", host=APP_HOST, port=APP_PORT, reload=False)


if __name__ == "__main__":
    if "--server" in sys.argv:
        run_server()
    else:
        asyncio.run(run_cli_search())
