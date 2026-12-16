from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class RawListing:
    """What every data source must be able to produce, whatever its own format is."""

    source: str
    source_listing_id: str
    name: str
    kind: str  # hotel | motel | airbnb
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

    def search(self, city: str, stay_date: date) -> list[RawListing]: ...
