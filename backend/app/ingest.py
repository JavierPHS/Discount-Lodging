from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import LodgingSource
from app.models import Listing, PriceSnapshot


def ingest(session: Session, source: LodgingSource, city: str, stay_date: date) -> int:
    """Pull listings from a source, upsert the places, and append a new price snapshot for each."""
    raw_listings = source.search(city, stay_date)

    for raw in raw_listings:
        listing = session.scalar(
            select(Listing).where(
                Listing.source == raw.source,
                Listing.source_listing_id == raw.source_listing_id,
            )
        )
        if listing is None:
            listing = Listing(
                source=raw.source,
                source_listing_id=raw.source_listing_id,
                name=raw.name,
                kind=raw.kind,
                star_class=raw.star_class,
                lat=raw.lat,
                lng=raw.lng,
                city=raw.city,
                url=raw.url,
            )
            session.add(listing)
            session.flush()  # assigns listing.id

        session.add(
            PriceSnapshot(
                listing_id=listing.id,
                stay_date=raw.stay_date,
                nightly_price=raw.nightly_price,
                currency=raw.currency,
            )
        )

    session.commit()
    return len(raw_listings)
