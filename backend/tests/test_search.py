"""Tests for POST /search and the extra filters on find_deals. The parser is faked."""

from datetime import date

import pytest

from app.db import SessionLocal
from app.main import app
from app.nlq import ParseError, ParserUnavailable, SearchFilters
from app.routes_search import get_parser
from app.scoring import find_deals

STAY = date(2027, 1, 16)


class FakeParser:
    def __init__(self, filters=None, error=None):
        self.filters = filters
        self.error = error

    def parse(self, query, today):
        if self.error:
            raise self.error
        return self.filters


@pytest.fixture
def use_parser():
    def _use(parser):
        app.dependency_overrides[get_parser] = lambda: parser

    yield _use
    app.dependency_overrides.clear()


@pytest.fixture
def austin(client):
    """Synthetic Austin data for one night."""
    r = client.post("/ingest", json={"city": "Austin", "stay_date": STAY.isoformat()})
    assert r.status_code == 200
    return client


def test_search_applies_the_parsed_filters(austin, use_parser):
    use_parser(
        FakeParser(
            SearchFilters(
                city="Austin",
                stay_date=STAY,
                kinds=["motel"],
                max_price=100,
                min_discount=0.1,
                unsupported=["pet friendly"],
                notes="Used Saturday night.",
            )
        )
    )
    r = austin.post(
        "/search",
        json={"query": "pet friendly motels in Austin under $100 this Saturday", "source": "fixture"},
    )
    assert r.status_code == 200
    body = r.json()

    assert body["filters"]["unsupported"] == ["pet friendly"]
    assert body["filters"]["notes"] == "Used Saturday night."
    assert body["deals"], "the fixture has cheap motels in Austin on this night"
    assert all(d["kind"] == "motel" for d in body["deals"])
    assert all(d["nightly_price"] <= 100 for d in body["deals"])
    assert all(d["pct_below_median"] >= 0.1 for d in body["deals"])


def test_search_without_a_city_asks_for_one(client, use_parser):
    use_parser(FakeParser(SearchFilters(stay_date=STAY, kinds=["motel"])))
    r = client.post("/search", json={"query": "motels this saturday"})

    assert r.status_code == 422
    assert "city" in r.json()["detail"]["message"]
    assert r.json()["detail"]["filters"]["kinds"] == ["motel"]


def test_search_without_a_date_asks_for_one(client, use_parser):
    use_parser(FakeParser(SearchFilters(city="Austin")))
    r = client.post("/search", json={"query": "motels in Austin"})

    assert r.status_code == 422
    assert "date" in r.json()["detail"]["message"]


def test_parser_errors_map_to_http_errors(client, use_parser):
    use_parser(FakeParser(error=ParseError("nope")))
    assert client.post("/search", json={"query": "gibberish"}).status_code == 422

    use_parser(FakeParser(error=ParserUnavailable("model is down")))
    assert client.post("/search", json={"query": "motels in Austin"}).status_code == 502


def test_search_without_an_api_key_is_a_clear_503(client, monkeypatch):
    monkeypatch.setattr("app.routes_search.settings.anthropic_api_key", None)
    r = client.post("/search", json={"query": "motels in Austin tonight"})

    assert r.status_code == 503
    assert "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_unknown_source_is_a_400(client, use_parser):
    use_parser(FakeParser(SearchFilters(city="Austin", stay_date=STAY)))
    r = client.post("/search", json={"query": "motels in Austin", "source": "nope"})
    assert r.status_code == 400


def test_price_cap_does_not_change_the_baseline(austin):
    with SessionLocal() as session:
        everything = find_deals(
            session, "Austin", STAY, min_discount=0.1, limit=100, source="fixture"
        )
        target = everything[0]
        capped = find_deals(
            session,
            "Austin",
            STAY,
            min_discount=0.1,
            limit=100,
            source="fixture",
            max_price=float(target["nightly_price"]),
        )

    match = next(d for d in capped if d["listing_id"] == target["listing_id"])
    # If the cap leaked into the baseline, the median and discount would shift.
    assert match["median_price"] == target["median_price"]
    assert match["pct_below_median"] == target["pct_below_median"]
    assert all(d["nightly_price"] <= target["nightly_price"] for d in capped)


def test_kind_and_star_filters(austin):
    with SessionLocal() as session:
        hotels = find_deals(
            session, "Austin", STAY, min_discount=0.05, limit=100, source="fixture",
            kinds=["hotel"], min_star=3,
        )
        starred = find_deals(
            session, "Austin", STAY, min_discount=0.05, limit=100, source="fixture", min_star=1,
        )

    assert all(d["kind"] == "hotel" and d["star_class"] >= 3 for d in hotels)
    # Rentals have no star class, so any star filter leaves them out.
    assert all(d["kind"] != "rental" for d in starred)
