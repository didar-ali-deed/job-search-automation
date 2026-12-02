"""Discover page extractors from modules in this package."""
from importlib import import_module
from inspect import isabstract, isclass
from pkgutil import iter_modules

from app.sources.base import BaseSourceExtractor


def get_source_extractors() -> tuple[type[BaseSourceExtractor], ...]:
    """Load extractor modules and return handlers from most to least specific."""
    package = import_module("app.sources")
    for module in iter_modules(package.__path__):
        if module.name not in {"base", "registry"}:
            import_module(f"{package.__name__}.{module.name}")
    extractors = {
        candidate for candidate in BaseSourceExtractor.__subclasses__()
        if isclass(candidate) and not isabstract(candidate)
    }
    return tuple(sorted(extractors, key=lambda cls: (-getattr(cls, "priority", 50), cls.__module__)))


def get_source_extractor(url: str) -> type[BaseSourceExtractor]:
    """Select the first matching source, with the generic handler last."""
    for extractor in get_source_extractors():
        if extractor.can_handle(url):
            return extractor
    raise LookupError(f"No source extractor handles {url}")
