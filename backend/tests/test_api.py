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

    r = client.get("/deals", params={"city": "Austin", "stay_date": stay, "min_discount": 0.2})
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
    deals = client.get("/deals", params={"city": "Austin", "stay_date": "2027-01-16"}).json()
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
