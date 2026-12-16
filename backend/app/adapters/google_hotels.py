"""Google Hotels prices through SerpApi (https://serpapi.com/google-hotels-api).

Google has no public price-search API of its own, so SerpApi fetches and parses Google Hotels.
Each page of results (about 20 properties) costs one search from your SerpApi quota.
"""

import re
from datetime import date, timedelta

import httpx

from app.adapters.base import RawListing, SourceError

SERPAPI_URL = "https://serpapi.com/search.json"

# Google doesn't label motels, so we go by name. Everything else of type "hotel" is a hotel.
MOTEL_PATTERN = re.compile(r"\b(motel|motor\s+(lodge|inn|court|hotel))\b", re.IGNORECASE)

# Pre-tax first so prices stay comparable between listings; fall back if it's missing.
PRICE_KEYS = ("extracted_before_taxes_fees", "extracted_display_price", "extracted_lowest")

NO_RESULTS_MARKER = "hasn't returned any results"


class GoogleHotelsSource:
    name = "google_hotels"
    metered = True

    def __init__(
        self,
        api_key: str,
        client: httpx.Client | None = None,
        max_pages: int = 3,
        adults: int = 2,
        currency: str = "USD",
    ):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=30.0)
        self.max_pages = max_pages
        self.adults = adults
        self.currency = currency

    def search(self, city: str, stay_date: date) -> list[RawListing]:
        params: dict = {
            "engine": "google_hotels",
            "q": f"{city} hotels",
            "check_in_date": stay_date.isoformat(),
            "check_out_date": (stay_date + timedelta(days=1)).isoformat(),
            "adults": self.adults,
            "currency": self.currency,
            "gl": "us",
            "hl": "en",
            "api_key": self.api_key,
        }

        listings: list[RawListing] = []
        seen: set[str] = set()

        for _ in range(self.max_pages):
            data = self._get(params)
            for prop in data.get("properties", []):
                raw = self._parse(prop, city, stay_date)
                if raw is not None and raw.source_listing_id not in seen:
                    seen.add(raw.source_listing_id)
                    listings.append(raw)

            next_token = (data.get("serpapi_pagination") or {}).get("next_page_token")
            if not next_token:
                break
            params = {**params, "next_page_token": next_token}

        return listings

    def _get(self, params: dict) -> dict:
        try:
            response = self.client.get(SERPAPI_URL, params=params)
        except httpx.HTTPError as exc:
            # str(exc) can include the request URL, and the URL contains the API key.
            raise SourceError(f"SerpApi request failed ({type(exc).__name__})") from None

        try:
            data = response.json()
        except ValueError:
            data = None

        if isinstance(data, dict) and data.get("error"):
            error = str(data["error"])
            if NO_RESULTS_MARKER in error:
                return {}
            raise SourceError(f"SerpApi error: {error[:200]}")
        if response.status_code >= 400:
            raise SourceError(f"SerpApi returned HTTP {response.status_code}")
        if not isinstance(data, dict):
            raise SourceError("SerpApi returned an unreadable response")
        return data

    def _parse(self, prop: dict, city: str, stay_date: date) -> RawListing | None:
        """Turn one SerpApi property into a RawListing, or None if it's unusable."""
        token = prop.get("property_token")
        name = prop.get("name")
        coords = prop.get("gps_coordinates") or {}
        price = _nightly_price(prop.get("rate_per_night"))

        if not (token and name and price is not None):
            return None  # no price usually means sold out for that night
        if coords.get("latitude") is None or coords.get("longitude") is None:
            return None

        if prop.get("type") != "hotel":
            kind, star_class = "rental", None  # vacation rentals have no star class
        else:
            kind = "motel" if MOTEL_PATTERN.search(name) else "hotel"
            stars = prop.get("extracted_hotel_class")
            star_class = stars if isinstance(stars, int) and 1 <= stars <= 5 else None

        return RawListing(
            source=self.name,
            source_listing_id=token,
            name=name,
            kind=kind,
            star_class=star_class,
            lat=float(coords["latitude"]),
            lng=float(coords["longitude"]),
            city=city,
            url=prop.get("link"),
            nightly_price=price,
            currency=self.currency,
            stay_date=stay_date,
        )


def _nightly_price(rate: dict | None) -> float | None:
    if not rate:
        return None
    for key in PRICE_KEYS:
        value = rate.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    return None
