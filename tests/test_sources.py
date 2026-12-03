"""Extractor registry selects the specific ATS parser before its generic fallback."""
from app.sources.ashby import AshbyExtractor
from app.sources.career_pages import CareerPagesExtractor
from app.sources.registry import get_source_extractor


def test_registry_selects_specific_and_generic_extractors():
    assert get_source_extractor("https://jobs.ashbyhq.com/example/123") is AshbyExtractor
    assert get_source_extractor("https://careers.example.org/jobs/123") is CareerPagesExtractor


def test_ats_extractors_require_real_hostname_suffixes():
    assert get_source_extractor("https://greenhouse.io.attacker.test/job") is CareerPagesExtractor
    assert get_source_extractor("https://jobs.lever.co.attacker.test/job") is CareerPagesExtractor
