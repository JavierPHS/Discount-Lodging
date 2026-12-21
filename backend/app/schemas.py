from datetime import datetime

from pydantic import BaseModel


class DealOut(BaseModel):
    listing_id: int
    source: str
    name: str
    kind: str
    star_class: int | None
    url: str | None
    lat: float
    lng: float
    nightly_price: float
    currency: str
    captured_at: datetime
    median_price: float
    peer_count: int
    pct_below_median: float
