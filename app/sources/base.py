"""Base class for Job Source Extractors."""
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from bs4 import BeautifulSoup
from urllib.parse import urlparse

class BaseSourceExtractor(ABC):
    """Abstract base class for extracting job vacancies from career portals."""
    priority = 50

    @classmethod
    @abstractmethod
    def can_handle(cls, url: str) -> bool:
        """Determines whether this source extractor applies to the URL."""
        pass

    @classmethod
    @abstractmethod
    def extract_details(cls, soup: BeautifulSoup, url: str, page_text: str = "") -> Dict[str, Any]:
        """Extracts job details, company, location, application url, and status."""
        pass

    @staticmethod
    def extract_domain(url: str) -> str:
        try:
            return (urlparse(url).hostname or "").lower()
        except Exception:
            return ""
