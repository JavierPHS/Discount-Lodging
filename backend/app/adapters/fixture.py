"""Synthetic lodging data so the whole pipeline works before any real provider is wired in.

Deterministic: the same (city, date) always gives the same results, which keeps tests stable.
About 12% of listings get a planted discount so the scoring has bargains to find.
"""

import random
from datetime import date

from app.adapters.base import RawListing

CITY_CENTERS = {
    "los angeles": (34.0522, -118.2437),
    "austin": (30.2672, -97.7431),
    "seattle": (47.6062, -122.3321),
}
DEFAULT_CENTER = (34.0522, -118.2437)

BASE_PRICE = {1: 55.0, 2: 80.0, 3: 120.0, 4: 190.0}
RENTAL_BASE_PRICE = 110.0

ADJECTIVES = ["Sunset", "Harbor", "Maple", "Grand", "Quiet", "Old Town", "Lakeside", "Summit"]
NOUNS = ["Inn", "Lodge", "Suites", "Retreat", "House", "Stay", "Court", "Plaza"]


class FixtureSource:
    name = "fixture"
    metered = False

    def __init__(self, listing_count: int = 60):
        self.listing_count = listing_count

    def search(self, city: str, stay_date: date) -> list[RawListing]:
        center = CITY_CENTERS.get(city.lower(), DEFAULT_CENTER)
        weekend_uplift = 1.25 if stay_date.weekday() in (4, 5) else 1.0
        listings: list[RawListing] = []

        for i in range(self.listing_count):
            # Attributes depend only on (city, i) so a listing is the same place every day.
            attrs = random.Random(f"{city.lower()}:{i}")
            kind = attrs.choices(["hotel", "motel", "rental"], weights=[50, 25, 25])[0]
            if kind == "hotel":
                star_class, base = (s := attrs.choice([2, 3, 4])), BASE_PRICE[s]
            elif kind == "motel":
                star_class, base = (s := attrs.choice([1, 2])), BASE_PRICE[s]
            else:
                star_class, base = None, RENTAL_BASE_PRICE
            name = f"{attrs.choice(ADJECTIVES)} {attrs.choice(NOUNS)}"
            lat = center[0] + attrs.uniform(-0.05, 0.05)
            lng = center[1] + attrs.uniform(-0.05, 0.05)

            # Price also depends on the date, so snapshots differ per night.
            pr = random.Random(f"{city.lower()}:{i}:{stay_date.isoformat()}")
            price = base * weekend_uplift * pr.uniform(0.9, 1.15)
            if pr.random() < 0.12:  # planted bargain
                price *= pr.uniform(0.55, 0.75)

            listings.append(
                RawListing(
                    source=self.name,
                    source_listing_id=f"{city.lower().replace(' ', '-')}-{i}",
                    name=f"{name} ({kind.title()} {i})",
                    kind=kind,
                    star_class=star_class,
                    lat=lat,
                    lng=lng,
                    city=city,
                    url=None,
                    nightly_price=round(price, 2),
                    currency="USD",
                    stay_date=stay_date,
                )
            )
        return listings
