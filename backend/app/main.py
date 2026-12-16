from contextlib import asynccontextmanager
from datetime import date, datetime

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.adapters import get_source
from app.db import engine, get_session
from app.ingest import ingest
from app.models import Base
from app.scoring import find_deals


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Step 1 only. Replaced by Alembic migrations in the next milestone.
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="StayDip", lifespan=lifespan)


class IngestIn(BaseModel):
    city: str
    stay_date: date
    source: str = "fixture"


class IngestOut(BaseModel):
    source: str
    city: str
    stay_date: date
    listings_ingested: int


class DealOut(BaseModel):
    listing_id: int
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
    except KeyError:
        raise HTTPException(status_code=400, detail=f"Unknown source: {body.source}")
    count = ingest(session, source, body.city, body.stay_date)
    return IngestOut(
        source=body.source,
        city=body.city,
        stay_date=body.stay_date,
        listings_ingested=count,
    )


@app.get("/deals", response_model=list[DealOut])
def deals(
    city: str,
    stay_date: date,
    min_discount: float = Query(0.2, ge=0.0, lt=1.0),
    limit: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
):
    return find_deals(session, city, stay_date, min_discount=min_discount, limit=limit)
