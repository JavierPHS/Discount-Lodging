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
