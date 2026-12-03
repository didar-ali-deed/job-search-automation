"""Job discovery engine. Generates targeted queries, executes search engine discovery,
identifies official career pages, extracts job details, filters by search mode, and stores in SQLite.
"""
import asyncio
import json
import logging
import uuid
from datetime import datetime
from typing import List, Dict, Any, Optional
from urllib.parse import urlparse
from sqlalchemy.orm import Session

from app.config import (
    MODE_PAKISTAN_ALL,
    MODE_REMOTE_PAKISTAN,
    MODE_OVERSEAS,
    MODE_PAKISTAN_ONSITE,
    PAKISTAN_CITIES,
    OVERSEAS_TARGETS,
    SUPPORTED_ATS_DOMAINS
)
from app.browser.search_engines import SearchEngineManager
from app.services.verification import VerificationService
from app.services.deduplication import DeduplicationService
from app.services.job_parser import JobParser
from app.services.scoring import RELATED_TITLES, score_job
from app.models import Job, SearchTask, VerificationLog

logger = logging.getLogger(__name__)


class DiscoveryEngine:
    """Orchestrates job searching, query synthesis, verification, and persistence."""

    def __init__(self, db: Session):
        self.db = db
        self.search_mgr = SearchEngineManager()
        self.verification_svc = VerificationService()

    async def close(self):
        await self.search_mgr.close()
        await self.verification_svc.close()

    def generate_search_queries(self, title: str, mode: str) -> List[str]:
        """Synthesizes high-yield, targeted search queries based on job title and mode."""
        clean_title = title.strip()
        related_titles = RELATED_TITLES.get(clean_title.lower(), ())
        search_titles = [clean_title, *related_titles[:2]]
        queries = []

        if mode == MODE_PAKISTAN_ALL:
            # Nationwide official careers and top cities
            queries.extend([
                f'"{clean_title}" Pakistan official careers',
                f'"{clean_title}" site:greenhouse.io Pakistan',
                f'"{clean_title}" site:jobs.lever.co Pakistan',
                f'"{clean_title}" site:ashbyhq.com Pakistan',
                f'"{clean_title}" Lahore careers vacancy',
                f'"{clean_title}" Islamabad jobs official careers',
                f'"{clean_title}" Karachi careers apply',
                f'"{clean_title}" Rawalpindi recruitment',
                f'"{clean_title}" Faisalabad Peshawar jobs',
            ])
        elif mode == MODE_REMOTE_PAKISTAN:
            # Pakistan-eligible remote only
            queries.extend([
                f'"{clean_title}" "remote" "Pakistan" careers',
                f'"{clean_title}" "remote (worldwide)" site:greenhouse.io',
                f'"{clean_title}" "remote" "worldwide" site:jobs.lever.co',
                f'"{clean_title}" "worldwide remote" site:ashbyhq.com',
                f'"{clean_title}" remote "anywhere" apply official',
                f'"{clean_title}" "remote - EMEA" Pakistan eligible',
            ])
        elif mode == MODE_OVERSEAS:
            # Relocation & Gulf priority
            queries.extend([
                f'"{clean_title}" Dubai careers official',
                f'"{clean_title}" Abu Dhabi jobs careers',
                f'"{clean_title}" Riyadh careers visa sponsorship',
                f'"{clean_title}" Saudi Arabia jobs official',
                f'"{clean_title}" Qatar Doha careers vacancy',
                f'"{clean_title}" Kuwait careers recruitment',
                f'"{clean_title}" relocation "visa sponsorship" careers',
            ])
        elif mode == MODE_PAKISTAN_ONSITE:
            # Strictly onsite physical attendance
            queries.extend([
                f'"{clean_title}" "onsite" Pakistan careers',
                f'"{clean_title}" Lahore office based vacancy apply',
                f'"{clean_title}" Karachi onsite recruitment',
                f'"{clean_title}" Islamabad onsite careers',
                f'"{clean_title}" bank hospital university Pakistan "{clean_title}"',
                f'"{clean_title}" Rawalpindi Sialkot Multan jobs onsite',
            ])
        else:
            queries.append(f'"{clean_title}" careers apply')

        # Add mode-specific variants after exact-title searches.
        core_queries = list(queries)
        related_queries = []
        for related_title in search_titles[1:]:
            related_queries.extend(
                query.replace(f'"{clean_title}"', f'"{related_title}"')
                for query in core_queries[:2]
            )

        return [*core_queries[:4], *related_queries, *core_queries[4:]]

    async def execute_search(
        self,
        task_id: str,
        job_titles: List[str],
        mode: str,
        max_results_per_title: int = 15,
        source: Optional[str] = None,
    ) -> SearchTask:
        """Executes full search lifecycle for a set of titles."""
        task = self.db.query(SearchTask).filter(SearchTask.id == task_id).first()
        if not task:
            task = SearchTask(
                id=task_id,
                job_titles=",".join(job_titles),
                mode=mode,
                status="RUNNING"
            )
            self.db.add(task)
            self.db.commit()
        else:
            task.status = "RUNNING"
            self.db.commit()

        total_discovered = 0
        verified_open_count = 0

        try:
            for title in job_titles:
                queries = self.generate_queries_for_title(title, mode)
                candidates: List[Dict[str, str]] = []

                # Execute queries across search engines with fallback
                for q in queries[:8]:
                    try:
                        results = await self.search_mgr.search(q, max_results=10, source=source)
                        for r in results:
                            # Prioritize direct career pages and ATS URLs
                            if self._is_promising_career_url(r["url"]):
                                candidates.append({**r, "_query": q})
                    except Exception as e:
                        logger.warning(f"Error querying '{q}': {e}")

                # Process candidates
                unique_candidates = {}
                for candidate in candidates:
                    canonical_url = DeduplicationService.normalize_url(candidate["url"])
                    if canonical_url and canonical_url not in unique_candidates:
                        unique_candidates[canonical_url] = candidate
                ranked_candidates = sorted(
                    unique_candidates.values(),
                    key=lambda candidate: self._candidate_rank(candidate, title),
                    reverse=True,
                )
                for cand in ranked_candidates[:max_results_per_title]:
                    url = cand["url"]
                    # Step 1: Verify vacancy
                    verification_res = await self.verification_svc.verify_url(url)
                    extracted = verification_res.get("extracted_details", {})
                    
                    job_name = (extracted.get("job_title") or "").strip()
                    company = (extracted.get("company") or "").strip()
                    location = (extracted.get("location") or "Unspecified").strip()

                    # Search result snippets and URL slugs are not enough to establish
                    # that a page is a real, identifiable job posting.
                    if not job_name or not company:
                        logger.info("Skipping posting without an extracted title and company: %s", url)
                        continue
                    if verification_res["vacancy_status"] in {"CLOSED", "EXPIRED"}:
                        logger.info("Skipping closed posting: %s", url)
                        continue

                    # Step 2: Parse country, work mode, and eligibility
                    combined_text = f"{job_name} {company} {cand.get('snippet', '')} {extracted.get('description', '')}"
                    country, resolved_location = JobParser.parse_country_and_city(combined_text, location, mode)
                    work_mode = extracted.get("work_mode") or JobParser.parse_work_mode(combined_text, location)
                    metadata_text = f"{job_name} {extracted.get('description', '')}"
                    salary_min, salary_max, salary_currency = JobParser.extract_salary(metadata_text)
                    if extracted.get("salary_min") is not None or extracted.get("salary_max") is not None:
                        try:
                            salary_min = int(float(str(extracted.get("salary_min") or extracted.get("salary_max")).replace(",", "")))
                            salary_max = int(float(str(extracted.get("salary_max") or extracted.get("salary_min")).replace(",", "")))
                            salary_currency = extracted.get("salary_currency") or salary_currency
                        except (TypeError, ValueError):
                            logger.debug("Ignoring unparseable structured salary for %s", url)
                    employment_type = extracted.get("employment_type")
                    if isinstance(employment_type, list):
                        employment_type = employment_type[0] if employment_type else None
                    employment_type_key = str(employment_type or "").upper().replace("-", "_").replace(" ", "_")
                    employment_type = {
                        "FULL_TIME": "Full-time", "PART_TIME": "Part-time", "CONTRACTOR": "Contract",
                        "CONTRACT": "Contract", "TEMPORARY": "Temporary", "INTERN": "Internship",
                        "INTERN_SHIP": "Internship",
                    }.get(employment_type_key) or JobParser.extract_employment_type(metadata_text)
                    required_skills = extracted.get("required_skills") or JobParser.extract_required_skills(metadata_text)
                    if isinstance(required_skills, str):
                        required_skills = [skill.strip() for skill in required_skills.split(",") if skill.strip()]

                    # Step 3: Validate against mode requirements
                    if not self._passes_mode_filter(mode, work_mode, country, combined_text):
                        continue

                    # Visa sponsorship detection for overseas
                    visa_status = JobParser.detect_visa_sponsorship(combined_text)
                    if mode == MODE_OVERSEAS and visa_status in {"Not mentioned", "Not offered"}:
                        continue
                    relevance = score_job(
                        job_name, company, resolved_location,
                        extracted.get("description", ""), target_title=title,
                    )
                    if not relevance["eligible"]:
                        continue

                    # Step 4: Generate canonical fingerprint & check duplicate
                    fingerprint = DeduplicationService.generate_fingerprint(job_name, company, resolved_location, url)
                    existing_job = self.db.query(Job).filter(Job.fingerprint == fingerprint).first()

                    status_label = verification_res["vacancy_status"]
                    direct_apply = verification_res.get("direct_apply_url")

                    if existing_job:
                        # Update verification status
                        existing_job.vacancy_status = status_label
                        existing_job.direct_apply_url = direct_apply or existing_job.direct_apply_url
                        existing_job.last_verified_at = datetime.utcnow()
                        self.db.commit()
                        continue

                    # Step 5: Save new job
                    new_job = Job(
                        fingerprint=fingerprint,
                        job_title=job_name[:250],
                        company=company[:250],
                        location=resolved_location[:250],
                        country=country[:100],
                        work_mode=work_mode,
                        employment_type=employment_type,
                        experience_level=JobParser.extract_experience_level(metadata_text),
                        salary_min=salary_min,
                        salary_max=salary_max,
                        salary_currency=salary_currency,
                        required_skills=json.dumps(required_skills),
                        original_vacancy_url=url,
                        official_career_url=extracted.get("official_career_url", url),
                        direct_apply_url=direct_apply,
                        source_domain=extracted.get("source_domain", DeduplicationService.normalize_url(url).split("/")[0]),
                        description=extracted.get("description", "")[:1000],
                        relevance_score=relevance["score"],
                        score_breakdown=json.dumps(relevance["breakdown"], sort_keys=True),
                        job_track=relevance["track"],
                        vacancy_status=status_label,
                        verification_notes=verification_res.get("verification_notes", ""),
                        visa_sponsorship=visa_status,
                        publication_date=(str(extracted.get("publication_date"))[:10] if extracted.get("publication_date") else None),
                        application_deadline=(str(extracted.get("application_deadline"))[:10] if extracted.get("application_deadline") else None),
                        search_task_id=task.id,
                        last_verified_at=datetime.utcnow()
                    )
                    self.db.add(new_job)
                    self.db.flush()

                    # Audit log
                    log = VerificationLog(
                        job_id=new_job.id,
                        checked_url=url,
                        http_status=verification_res.get("http_status"),
                        status_result=status_label,
                        reason=verification_res.get("verification_notes")
                    )
                    self.db.add(log)
                    self.db.commit()

                    total_discovered += 1
                    if status_label in ("VERIFIED OPEN", "APPLICATION PAGE AVAILABLE"):
                        verified_open_count += 1

            task.status = "COMPLETED"
            task.total_found = total_discovered
            task.verified_open_count = verified_open_count
            task.completed_at = datetime.utcnow()
            self.db.commit()

        except Exception as e:
            logger.exception("Search task %s failed", task_id)
            self.db.rollback()
            failed_task = self.db.query(SearchTask).filter(SearchTask.id == task_id).first()
            if failed_task is not None:
                failed_task.status = "FAILED"
                failed_task.error_message = str(e)[:2000]
                failed_task.completed_at = datetime.utcnow()
                try:
                    self.db.commit()
                except Exception:
                    self.db.rollback()
                    logger.exception("Could not persist failure state for search task %s", task_id)
        finally:
            try:
                await self.close()
            except Exception:
                logger.exception("Could not close search resources for task %s", task_id)

        return self.db.query(SearchTask).filter(SearchTask.id == task_id).first() or task

    def generate_queries_for_title(self, title: str, mode: str) -> List[str]:
        return self.generate_search_queries(title, mode)

    def _is_promising_career_url(self, url: str) -> bool:
        """Prioritizes direct ATS and company career subdomains, avoids spam/ad sites."""
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        path = parsed.path.lower()
        # Match ATS host boundaries; a URL path or query must not impersonate an ATS.
        if any(host == ats or host.endswith(f".{ats}") for ats in SUPPORTED_ATS_DOMAINS):
            return True
        # Career subdomains / paths
        if any(k in path for k in ("/career", "/job", "/vacancy", "/apply")) or host.startswith("careers."):
            # Avoid typical social media search noise
            if not any(host == bad or host.endswith(f".{bad}") for bad in (
                "facebook.com", "instagram.com", "tiktok.com", "pinterest.com"
            )):
                return True
        return False

    @staticmethod
    def _candidate_rank(candidate: Dict[str, str], target_title: str) -> int:
        """Rank search hits by title evidence before spending requests on verification."""
        result_title = candidate.get("title", "").lower()
        snippet = candidate.get("snippet", "").lower()
        target_words = [word for word in target_title.lower().split() if len(word) > 1]
        title_hits = sum(word in result_title for word in target_words)
        snippet_hits = sum(word in snippet for word in target_words)
        exact_phrase = 20 if target_title.lower() in result_title else 0
        ats_boost = 5 if any(host in candidate.get("url", "").lower() for host in SUPPORTED_ATS_DOMAINS) else 0
        return exact_phrase + title_hits * 4 + snippet_hits + ats_boost

    def _passes_mode_filter(self, mode: str, work_mode: str, country: str, text: str) -> bool:
        """Enforces strict mode rules:
        - Mode 1: Pakistan All (Pakistan only, any work mode)
        - Mode 2: Remote Pakistan-Eligible (Remote only, Pakistan eligible, not US/UK/EU only)
        - Mode 3: Overseas (Outside Pakistan, priority to GCC/visa sponsorship)
        - Mode 4: Pakistan Strictly Onsite (Pakistan only, strictly Onsite, no Remote or Hybrid)
        """
        if mode == MODE_PAKISTAN_ALL:
            return country.lower() == "pakistan"

        elif mode == MODE_REMOTE_PAKISTAN:
            if work_mode != "Remote":
                return False
            return JobParser.check_pakistan_remote_eligibility(text)

        elif mode == MODE_OVERSEAS:
            return country.lower() not in {"pakistan", "unknown", "overseas"}

        elif mode == MODE_PAKISTAN_ONSITE:
            if country.lower() != "pakistan":
                return False
            # Strictly onsite, exclude hybrid and remote
            return work_mode == "Onsite"

        return True
