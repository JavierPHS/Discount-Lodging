from dataclasses import dataclass
from datetime import date
from typing import Protocol


class SourceError(Exception):
    """A data source failed (network error, bad key, quota used up).

    Messages must never contain secrets such as API keys.
    """


class SourceNotAvailable(Exception):
    """The requested source is unknown or not configured (e.g. missing API key)."""


@dataclass(frozen=True)
class RawListing:
    """What every data source must be able to produce, whatever its own format is."""

    source: str
    source_listing_id: str
    name: str
    kind: str  # hotel | motel | rental
    star_class: int | None
    lat: float
    lng: float
    city: str
    url: str | None
    nightly_price: float
    currency: str
    stay_date: date


class LodgingSource(Protocol):
    """Implement this once per data provider. Nothing else in the app knows providers exist."""

    name: str
    metered: bool  # True if each search costs money or uses up a quota

    def search(self, city: str, stay_date: date) -> list[RawListing]: ...
