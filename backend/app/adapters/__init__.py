from app.adapters.base import LodgingSource, RawListing
from app.adapters.fixture import FixtureSource

# Register new data providers here.
SOURCES: dict[str, LodgingSource] = {
    "fixture": FixtureSource(),
}


def get_source(name: str) -> LodgingSource:
    return SOURCES[name]  # KeyError if unknown; the API layer turns that into a 400


__all__ = ["LodgingSource", "RawListing", "SOURCES", "get_source"]
