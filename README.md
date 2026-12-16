# StayDip

Search a city and a night, and find lodging that is unusually cheap *compared to similar places*,
not just cheap in absolute terms.

**Status: Milestone 1.** Synthetic data end to end: Postgres, FastAPI, a swappable data-source
adapter, and SQL deal scoring. No frontend, LLM, or real data yet.

## Quickstart

Requires Docker and Python 3.11+.

```bash
docker compose up -d                      # Postgres (+ pgvector), also creates staydip_test

cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload             # API docs at http://localhost:8000/docs
```

In another terminal:

```bash
curl -X POST localhost:8000/ingest -H 'content-type: application/json' \
  -d '{"city": "Austin", "stay_date": "2027-01-16"}'

curl 'localhost:8000/deals?city=Austin&stay_date=2027-01-16&min_discount=0.2'
```

Run the tests (they use the separate `staydip_test` database):

```bash
cd backend && pytest
```

> If you already created the Postgres volume before `db/init.sql` existed, create the test
> database by hand: `docker compose exec db createdb -U staydip staydip_test`

## How it works

- `app/adapters/` — every data provider implements `LodgingSource` and returns `RawListing`s.
  The rest of the app never knows which provider it is talking to. `fixture.py` is fake data
  with planted bargains. A real provider is one new file plus one line in `adapters/__init__.py`.
- `app/ingest.py` — upserts listings, appends a price snapshot (history is never overwritten).
- `app/scoring.py` — one SQL query: latest snapshot per listing, median price per
  (kind, star class), and how far below that median each listing is.
- `app/main.py` — `/health`, `POST /ingest`, `GET /deals`.

## Roadmap

1. [x] Vertical slice on synthetic data
2. [ ] Alembic migrations (replace `create_all`) and a real data adapter
3. [ ] LLM query parsing ("quiet, pet-friendly, under $90") into structured filters
4. [ ] Review-risk agent plus a labeled eval set
5. [ ] pgvector semantic search
6. [ ] Next.js frontend, Langfuse tracing, scheduled snapshots and alerts, AWS deployment
