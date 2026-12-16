from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.base import LodgingSource
from app.models import Listing, PriceSnapshot


def ingest(session: Session, source: LodgingSource, city: str, stay_date: date) -> int:
    """Pull listings from a source, upsert the places, and append a new price snapshot for each."""
    # Fetch first: if the source fails, nothing has touched the database yet.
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


def has_recent_snapshots(
    session: Session, source_name: str, city: str, stay_date: date, max_age: timedelta
) -> bool:
    cutoff = datetime.now(timezone.utc) - max_age
    count = session.scalar(
        select(func.count(PriceSnapshot.id))
        .select_from(PriceSnapshot)
        .join(Listing, Listing.id == PriceSnapshot.listing_id)
        .where(
            Listing.source == source_name,
            func.lower(Listing.city) == city.lower(),
            PriceSnapshot.stay_date == stay_date,
            PriceSnapshot.captured_at >= cutoff,
        )
    )
    return (count or 0) > 0


def ingest_if_stale(
    session: Session,
    source: LodgingSource,
    city: str,
    stay_date: date,
    min_interval: timedelta,
    force: bool = False,
) -> tuple[int, bool]:
    """Like ingest(), but protects metered sources' quota. Returns (count, skipped)."""
    if (
        source.metered
        and not force
        and has_recent_snapshots(session, source.name, city, stay_date, min_interval)
    ):
        return 0, True
    return ingest(session, source, city, stay_date), False
