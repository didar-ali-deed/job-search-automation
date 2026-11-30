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
        """Strips query parameters, tracking tags (utm_*), and trailing slashes."""
        if not url:
            return ""
        parsed = urlparse(url)
        clean_path = parsed.path.rstrip("/")
        # We keep host and clean path
        return f"{parsed.netloc.lower()}{clean_path.lower()}"

    @classmethod
    def generate_fingerprint(cls, title: str, company: str, location: str, url: str) -> str:
        """Creates an SHA-256 fingerprint from company, title, and clean URL."""
        norm_title = cls.normalize_string(title)
        norm_company = cls.normalize_string(company)
        norm_url = cls.normalize_url(url)

        # Primary fingerprint: company + normalized job title + path
        raw_key = f"{norm_company}::{norm_title}::{norm_url}"
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
