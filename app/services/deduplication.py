"""Deduplication service utilizing cryptographic hashing of normalized vacancy attributes."""
import hashlib
import re
from urllib.parse import urlparse

class DeduplicationService:
    """Computes stable canonical fingerprints for jobs to eliminate duplicates."""

    @classmethod
    def normalize_string(cls, text: str) -> str:
        """Removes special characters, extra spaces, and lowercases text."""
        if not text:
            return ""
        cleaned = re.sub(r"[^\w\s]", "", text.lower())
        return " ".join(cleaned.split())

    @classmethod
    def normalize_url(cls, url: str) -> str:
        """Normalize host and path while discarding query strings and fragments."""
        if not url:
            return ""
        parsed = urlparse(url)
        clean_path = parsed.path.rstrip("/")
        # We keep host and clean path
        host = parsed.netloc.lower().removeprefix("www.")
        return f"{host}{clean_path.lower()}"

    @classmethod
    def generate_fingerprint(cls, title: str, company: str, location: str, url: str) -> str:
        """Hash normalized posting identity and canonical URL into a stable key."""
        norm_title = cls.normalize_string(title)
        norm_company = cls.normalize_string(company)
        norm_location = cls.normalize_string(location)
        norm_url = cls.normalize_url(url)

        raw_key = f"{norm_title}::{norm_company}::{norm_location}::{norm_url}"
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
