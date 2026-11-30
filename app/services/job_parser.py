"""Job parser service for extracting attributes, work mode, eligibility, and visa sponsorship."""
import re
from typing import Dict, Any, Tuple
from app.config import (
    PAKISTAN_CITIES,
    OVERSEAS_TARGETS,
    MODE_PAKISTAN_ALL,
    MODE_REMOTE_PAKISTAN,
    MODE_OVERSEAS,
    MODE_PAKISTAN_ONSITE
)

class JobParser:
    """Extracts and standardizes job attributes: location, work mode, visa sponsorship, eligibility."""

    ALL_PK_CITIES_LOWER = {
        city.lower(): (city, province)
        for province, cities in PAKISTAN_CITIES.items()
        for city in cities
    }

    # Common remote indicator terms
    REMOTE_KEYWORDS = ["remote", "work from home", "wfh", "telecommute", "distributed", "anywhere"]
    HYBRID_KEYWORDS = ["hybrid", "partially remote", "flexible location", "2 days in office", "3 days in office"]
    ONSITE_KEYWORDS = ["onsite", "on-site", "in-person", "office based", "physical attendance"]

    # Ineligible / restricted keywords for Pakistan applicants in Remote search
    EXCLUDED_REMOTE_TERMS = [
        "us only", "usa only", "us residents only", "us citizenship",
        "uk only", "uk residents only", "eu only", "canada only",
        "must be located in the us", "must reside in the united states",
        "authorized to work in the us", "w2 only", "no c2c"
    ]

    # Visa sponsorship indicator terms
    VISA_NOT_OFFERED_TERMS = [
        "no visa sponsorship",
        "not able to sponsor",
        "cannot sponsor visas",
        "sponsorship is not available",
        "must have valid residence permit",
        "local candidates only",
        "no relocation"
    ]

    VISA_CONFIRMED_TERMS = [
        "visa sponsorship provided",
        "visa sponsorship available",
        "full visa sponsorship",
        "relocation package provided",
        "relocation assistance provided",
        "we sponsor work visas",
        "sponsorship is available",
        "will sponsor visa",
        "relocation support"
    ]

    VISA_UNCLEAR_TERMS = [
        "visa sponsorship",
        "work permit",
        "international candidates welcome",
        "relocation assistance",
        "relocation"
    ]

    @classmethod
    def parse_work_mode(cls, text: str, location: str) -> str:
        """Determines if the position is Onsite, Hybrid, or Remote."""
        combined = f"{text} {location}".lower()

        # Check hybrid first as it often contains 'remote' and 'office'
        for kw in cls.HYBRID_KEYWORDS:
            if kw in combined:
                return "Hybrid"

        # Check explicit remote
        for kw in cls.REMOTE_KEYWORDS:
            if re.search(rf"\b{kw}\b", combined):
                # Verify if it's not hybrid disguised
                if "hybrid" in combined:
                    return "Hybrid"
                return "Remote"

        return "Onsite"

    @classmethod
    def parse_country_and_city(cls, text: str, location: str, mode: str) -> Tuple[str, str]:
        """Resolves country and city based on text and selected search mode."""
        combined = f"{location} {text}".lower()

        # Check Pakistan cities
        for city_lower, (city_proper, prov) in cls.ALL_PK_CITIES_LOWER.items():
            if re.search(rf"\b{re.escape(city_lower)}\b", combined):
                return "Pakistan", f"{city_proper}, Pakistan"

        # Check Overseas target countries and cities
        for country, cities in OVERSEAS_TARGETS.items():
            if country.lower() in combined:
                for c in cities:
                    if c.lower() in combined:
                        return country, f"{c}, {country}"
                return country, country
            for c in cities:
                if c.lower() in combined:
                    return country, f"{c}, {country}"

        if mode == MODE_REMOTE_PAKISTAN:
            return "Remote (Pakistan Eligible)", location or "Worldwide Remote"
        elif mode in (MODE_PAKISTAN_ALL, MODE_PAKISTAN_ONSITE):
            return "Pakistan", location if location and location != "Unspecified" else "Pakistan"
        else:
            return "Overseas", location or "International"

    @classmethod
    def check_pakistan_remote_eligibility(cls, text: str) -> bool:
        """Verifies if a remote job accepts Pakistani applicants (filters out US/UK/EU only)."""
        text_lower = text.lower()

        # Disqualify if US/UK/EU only
        for excl in cls.EXCLUDED_REMOTE_TERMS:
            if excl in text_lower:
                return False

        # Positive indicators
        positive_indicators = [
            "worldwide", "anywhere", "pakistan", "asia", "emea", "global",
            "contractor", "all countries", "remote - global", "remote (worldwide)"
        ]
        for pos in positive_indicators:
            if pos in text_lower:
                return True

        # If not explicitly restricted and is generic remote, default to eligible
        return True

    @classmethod
    def detect_visa_sponsorship(cls, text: str) -> str:
        """Extracts Visa sponsorship status: Confirmed, Mentioned but unclear, Not mentioned, Not offered."""
        text_lower = text.lower()

        for term in cls.VISA_NOT_OFFERED_TERMS:
            if term in text_lower:
                return "Not offered"

        for term in cls.VISA_CONFIRMED_TERMS:
            if term in text_lower:
                return "Confirmed"

        for term in cls.VISA_UNCLEAR_TERMS:
            if term in text_lower:
                return "Mentioned but unclear"

        return "Not mentioned"
