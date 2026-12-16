from app.adapters.base import (
    LodgingSource,
    RawListing,
    SourceError,
    SourceNotAvailable,
)
from app.adapters.fixture import FixtureSource
from app.adapters.google_hotels import GoogleHotelsSource
from app.config import settings

AVAILABLE_SOURCES = ("fixture", "google_hotels")


def get_source(name: str) -> LodgingSource:
    """Build a data source by name. Register new providers here."""
    if name == "fixture":
        return FixtureSource()
    if name == "google_hotels":
        if not settings.serpapi_api_key:
            raise SourceNotAvailable(
                "google_hotels needs SERPAPI_API_KEY set in your .env file"
            )
        return GoogleHotelsSource(api_key=settings.serpapi_api_key)
    raise SourceNotAvailable(
        f"Unknown source: {name}. Available: {', '.join(AVAILABLE_SOURCES)}"
    )


__all__ = [
    "AVAILABLE_SOURCES",
    "LodgingSource",
    "RawListing",
    "SourceError",
    "SourceNotAvailable",
    "get_source",
]
