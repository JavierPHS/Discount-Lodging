def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_unknown_source_is_rejected(client):
    r = client.post(
        "/ingest", json={"city": "Austin", "stay_date": "2027-01-16", "source": "nope"}
    )
    assert r.status_code == 400


def test_ingest_then_find_deals(client):
    stay = "2027-01-16"
    r = client.post("/ingest", json={"city": "Austin", "stay_date": stay})
    assert r.status_code == 200
    assert r.json()["listings_ingested"] == 60

    r = client.get(
        "/deals",
        params={"city": "Austin", "stay_date": stay, "min_discount": 0.2, "source": "fixture"},
    )
    assert r.status_code == 200
    deals = r.json()

    assert deals, "the fixture plants discounted listings, so some should be found"
    discounts = [d["pct_below_median"] for d in deals]
    assert discounts == sorted(discounts, reverse=True)
    assert all(x >= 0.2 for x in discounts)
    assert all(d["nightly_price"] < d["median_price"] for d in deals)


def test_second_ingest_adds_snapshots_not_listings(client):
    body = {"city": "Austin", "stay_date": "2027-01-16"}
    client.post("/ingest", json=body)
    client.post("/ingest", json=body)
    deals = client.get(
        "/deals",
        params={"city": "Austin", "stay_date": "2027-01-16", "source": "fixture"},
    ).json()
    # Still one row per listing even though each listing now has two snapshots.
    ids = [d["listing_id"] for d in deals]
    assert len(ids) == len(set(ids))


# --- metered sources and source configuration ---

from app.adapters.base import RawListing  # noqa: E402


class FakeMeteredSource:
    """Stands in for a paid source so we can test quota protection without spending any."""

    name = "fake_metered"
    metered = True

    def __init__(self):
        self.calls = 0

    def search(self, city, stay_date):
        self.calls += 1
        return [
            RawListing(
                source=self.name,
                source_listing_id=f"x-{i}",
                name=f"Fake {i}",
                kind="hotel",
                star_class=3,
                lat=1.0,
                lng=2.0,
                city=city,
                url=None,
                nightly_price=100.0 + i,
                currency="USD",
                stay_date=stay_date,
            )
            for i in range(2)
        ]


def test_metered_source_is_not_searched_again_while_data_is_fresh(client, monkeypatch):
    source = FakeMeteredSource()
    monkeypatch.setattr("app.main.get_source", lambda name: source)
    body = {"city": "Austin", "stay_date": "2027-01-16", "source": "fake_metered"}

    first = client.post("/ingest", json=body).json()
    assert first["listings_ingested"] == 2 and first["skipped"] is False

    second = client.post("/ingest", json=body).json()
    assert second["listings_ingested"] == 0 and second["skipped"] is True
    assert source.calls == 1  # no second search was spent

    forced = client.post("/ingest", json={**body, "force": True}).json()
    assert forced["listings_ingested"] == 2 and forced["skipped"] is False
    assert source.calls == 2


def test_google_source_without_api_key_is_a_clear_400(client, monkeypatch):
    monkeypatch.setattr("app.adapters.settings.serpapi_api_key", None)
    r = client.post(
        "/ingest",
        json={"city": "Austin", "stay_date": "2027-01-16", "source": "google_hotels"},
    )
    assert r.status_code == 400
    assert "SERPAPI_API_KEY" in r.json()["detail"]


# --- source filtering: fake data must never mix with real data ---

import pytest  # noqa: E402

from app.adapters.fixture import FixtureSource  # noqa: E402

STAY = "2027-01-16"


class FakeRealSource:
    """Six comparable listings with one at half price, standing in for a real provider."""

    name = "fake_real"
    metered = False

    def search(self, city, stay_date):
        prices = [100.0, 100.0, 100.0, 100.0, 100.0, 50.0]
        return [
            RawListing(
                source=self.name,
                source_listing_id=f"r-{i}",
                name=f"Real {i}",
                kind="hotel",
                star_class=3,
                lat=1.0,
                lng=2.0,
                city=city,
                url=None,
                nightly_price=price,
                currency="USD",
                stay_date=stay_date,
            )
            for i, price in enumerate(prices)
        ]


@pytest.fixture
def two_sources(client, monkeypatch):
    """Austin, one night, ingested from both the synthetic source and a pretend real one."""
    sources = {"fixture": FixtureSource(), "fake_real": FakeRealSource()}
    monkeypatch.setattr("app.main.get_source", lambda name: sources[name])
    monkeypatch.setattr("app.main.AVAILABLE_SOURCES", tuple(sources))
    for name in sources:
        r = client.post("/ingest", json={"city": "Austin", "stay_date": STAY, "source": name})
        assert r.status_code == 200
    return client


def test_deals_exclude_synthetic_data_by_default(two_sources):
    deals = two_sources.get("/deals", params={"city": "Austin", "stay_date": STAY}).json()

    assert len(deals) == 1
    assert deals[0]["source"] == "fake_real"
    # Exactly 0.5 proves the baseline came only from this source's six listings. If the
    # sixty synthetic hotels had been mixed in, the median (and so this number) would differ.
    assert deals[0]["pct_below_median"] == 0.5


def test_synthetic_data_can_be_requested_explicitly(two_sources):
    deals = two_sources.get(
        "/deals", params={"city": "Austin", "stay_date": STAY, "source": "fixture"}
    ).json()

    assert deals
    assert {d["source"] for d in deals} == {"fixture"}


def test_unknown_source_filter_is_a_400(client):
    r = client.get("/deals", params={"city": "Austin", "stay_date": STAY, "source": "nope"})
    assert r.status_code == 400
