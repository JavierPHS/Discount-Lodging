from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Listing(Base):
    """A place to stay. One row per (source, source_listing_id)."""

    __tablename__ = "listings"
    __table_args__ = (
        UniqueConstraint("source", "source_listing_id", name="uq_listing_source_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(50))
    source_listing_id: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20))  # hotel | motel | airbnb
    star_class: Mapped[int | None]  # NULL for unrated places (e.g. Airbnb)
    lat: Mapped[float]
    lng: Mapped[float]
    city: Mapped[str] = mapped_column(String(120), index=True)
    url: Mapped[str | None] = mapped_column(String(1000))

    snapshots: Mapped[list["PriceSnapshot"]] = relationship(back_populates="listing")


class PriceSnapshot(Base):
    """The price we saw for one night at one moment. Append-only: this is the history."""

    __tablename__ = "price_snapshots"
    __table_args__ = (
        Index("ix_snapshots_lookup", "listing_id", "stay_date", "captured_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id"))
    stay_date: Mapped[date] = mapped_column(Date)
    nightly_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    listing: Mapped[Listing] = relationship(back_populates="snapshots")
