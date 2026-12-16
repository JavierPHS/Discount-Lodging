"""Unit tests for the SerpApi adapter. No network, no database: HTTP is mocked."""

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from app.adapters.base import SourceError
from app.adapters.google_hotels import GoogleHotelsSource

FIXTURES = Path(__file__).parent / "fixtures"
STAY = date(2027, 1, 16)


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def make_source(handler, **kwargs) -> GoogleHotelsSource:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GoogleHotelsSource(api_key="test-key", client=client, **kwargs)


def paged_handler(requests_seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        if "next_page_token" in request.url.params:
            return httpx.Response(200, json=load("serpapi_hotels_page2.json"))
        return httpx.Response(200, json=load("serpapi_hotels_page1.json"))

    return handler


def test_parses_filters_and_dedupes_across_pages():
    seen: list = []
    listings = make_source(paged_handler(seen)).search("Austin", STAY)

    by_name = {listing.name: listing for listing in listings}
    assert set(by_name) == {
        "Riverside Inn & Suites",
        "Starlite Motel",
        "Cozy Bungalow near Downtown",
        "Grand Central Hotel",
    }  # sold-out and no-GPS properties are dropped; the duplicate on page 2 is ignored

    hotel = by_name["Riverside Inn & Suites"]
    assert (hotel.kind, hotel.star_class, hotel.nightly_price) == ("hotel", 3, 112.0)
    assert hotel.source_listing_id == "tok-hotel-1"

    motel = by_name["Starlite Motel"]
    assert (motel.kind, motel.star_class) == ("motel", 2)
    assert motel.nightly_price == 64.0  # fell back to the display price

    rental = by_name["Cozy Bungalow near Downtown"]
    assert (rental.kind, rental.star_class, rental.nightly_price) == ("rental", None, 139.0)


def test_sends_expected_params_and_follows_pagination():
    seen: list = []
    make_source(paged_handler(seen)).search("Austin", STAY)

    assert len(seen) == 2
    first = seen[0].url.params
    assert first["engine"] == "google_hotels"
    assert first["q"] == "Austin hotels"
    assert first["check_in_date"] == "2027-01-16"
    assert first["check_out_date"] == "2027-01-17"
    assert first["api_key"] == "test-key"

    second = seen[1].url.params
    assert second["next_page_token"] == "CBI="
    assert second["check_in_date"] == "2027-01-16"


def test_max_pages_caps_how_many_searches_are_spent():
    seen: list = []
    make_source(paged_handler(seen), max_pages=1).search("Austin", STAY)
    assert len(seen) == 1


def test_no_results_is_an_empty_list_not_an_error():
    def handler(request):
        return httpx.Response(
            200, json={"error": "Google hasn't returned any results for this query."}
        )

    assert make_source(handler).search("Nowhereville", STAY) == []


def test_api_errors_raise_source_error():
    def handler(request):
        return httpx.Response(401, json={"error": "Invalid API key."})

    with pytest.raises(SourceError, match="Invalid API key"):
        make_source(handler).search("Austin", STAY)


def test_network_errors_do_not_leak_the_api_key():
    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(SourceError) as excinfo:
        make_source(handler).search("Austin", STAY)
    assert "test-key" not in str(excinfo.value)
