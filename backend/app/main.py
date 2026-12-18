from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.adapters import AVAILABLE_SOURCES, SourceError, SourceNotAvailable, get_source
from app.config import settings
from app.db import engine, get_session
from app.ingest import ingest_if_stale
from app.models import Base
from app.scoring import find_deals


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Still create_all. Replaced by Alembic migrations in the next milestone.
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="StayDip", lifespan=lifespan)


class IngestIn(BaseModel):
    city: str
    stay_date: date
    source: str = "fixture"
    force: bool = False  # ignore the freshness guard on metered sources


class IngestOut(BaseModel):
    source: str
    city: str
    stay_date: date
    listings_ingested: int
    skipped: bool = False  # True if recent data already existed and no search was spent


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


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ingest", response_model=IngestOut)
def ingest_endpoint(body: IngestIn, session: Session = Depends(get_session)):
    try:
        source = get_source(body.source)
    except SourceNotAvailable as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    try:
        count, skipped = ingest_if_stale(
            session,
            source,
            body.city,
            body.stay_date,
            min_interval=timedelta(minutes=settings.ingest_min_interval_minutes),
            force=body.force,
        )
    except SourceError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    return IngestOut(
        source=body.source,
        city=body.city,
        stay_date=body.stay_date,
        listings_ingested=count,
        skipped=skipped,
    )


@app.get("/deals", response_model=list[DealOut])
def deals(
    city: str,
    stay_date: date,
    source: str | None = Query(
        None,
        description=(
            "Only use listings from this source. Omit it to use all real sources; the "
            "synthetic 'fixture' source is excluded unless you ask for it explicitly."
        ),
    ),
    min_discount: float = Query(0.2, ge=0.0, lt=1.0),
    limit: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
):
    if source is not None and source not in AVAILABLE_SOURCES:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown source: {source}. Available: {', '.join(AVAILABLE_SOURCES)}",
        )
    return find_deals(
        session, city, stay_date, min_discount=min_discount, limit=limit, source=source
    )
