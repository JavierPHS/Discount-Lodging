# cheap-lodging

Search a city and a night, and find lodging that is unusually cheap *compared to similar places*,
not just cheap in absolute terms.

**Status: Milestone 4.** Real Google Hotels prices (via SerpApi), a versioned database schema,
and natural-language search. No frontend yet.

## Quickstart

Requires Docker and Python 3.11+.

```bash
docker compose up -d                      # Postgres (+ pgvector), also creates staydip_test

cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head                      # create/upgrade the database tables
uvicorn app.main:app --reload             # API docs at http://localhost:8000/docs
```

`GET /deals` hides synthetic data unless you pass `source=fixture` (see "Fake data vs real data" below).

Easiest way to try it: open `http://localhost:8000/docs`, expand `POST /ingest`, click
"Try it out", then do the same for `GET /deals`.

To search in plain English instead, see "Natural-language search" below.

Or with curl (Mac/Linux):

```bash
curl -X POST localhost:8000/ingest -H 'content-type: application/json' \
  -d '{"city": "Austin", "stay_date": "2027-01-16"}'

curl 'localhost:8000/deals?city=Austin&stay_date=2027-01-16&min_discount=0.2&source=fixture'
```

Run the tests (they use the separate `staydip_test` database):

```bash
cd backend && pytest
```

## Using real data (Google Hotels via SerpApi)

Google has no public price-search API, so this uses [SerpApi](https://serpapi.com), which fetches
and parses Google Hotels for you.

1. Create a SerpApi account and copy your API key from the dashboard.
2. Copy `.env.example` to `.env` in the repo root and set `SERPAPI_API_KEY=your-key`.
   `.env` is gitignored. Never commit a real key.
3. Restart the server, then ingest with `"source": "google_hotels"`:

```bash
curl -X POST localhost:8000/ingest -H 'content-type: application/json' \
  -d '{"city": "Austin", "stay_date": "2027-01-16", "source": "google_hotels"}'
```

**Mind your quota.** SerpApi's free plan is 250 searches a month (50 an hour). Every page of
results (about 20 properties) is one search, and the adapter fetches up to 3 pages, so one
ingest costs up to 3. To protect the quota, metered sources are not re-fetched for the same
city and night within `INGEST_MIN_INTERVAL_MINUTES` (default 360); the response says
`"skipped": true` when that happens. Pass `"force": true` to override.

Prices are compared **before taxes and fees** where Google provides that figure.

## Database migrations (Alembic)

The database schema is versioned in `backend/alembic/versions/`. The app never creates tables
itself, so run migrations whenever you set up a database or pull new code:

```bash
cd backend
alembic upgrade head                                  # apply all pending migrations
alembic current                                       # which revision is this database at?
alembic history                                       # list all revisions
alembic revision --autogenerate -m "add rating column"  # write a migration from model changes
alembic downgrade -1                                  # undo the most recent migration
alembic check                                         # fail if models and migrations disagree
```

Workflow for a schema change: edit `app/models.py`, run `alembic revision --autogenerate -m "..."`,
**read the generated file in `alembic/versions/`** (autogenerate can miss things such as column
renames), then `alembic upgrade head`. Commit the model and the migration together. The test
suite builds its database from the migrations and fails if the models and migrations drift apart.

**Existing database created before Alembic?** Either start fresh (`docker compose down -v`, then
`docker compose up -d` and `alembic upgrade head`; this deletes all data), or keep your data and
tell Alembic the tables already exist: `alembic stamp head`.

## Fake data vs real data

The synthetic `fixture` source is for development and tests. So it can't pollute real results,
`GET /deals` **excludes it by default**, and every listing is compared only against listings
from the sources being queried:

| Request | Listings used |
|---|---|
| `/deals?city=...&stay_date=...` | all real sources (everything except `fixture`) |
| `...&source=google_hotels` | Google Hotels only |
| `...&source=fixture` | synthetic data only |

Each result includes its `source`. An unknown source name returns a 400.

Fake rows are never deleted automatically. To remove them from your dev database:

```bash
docker compose exec db psql -U staydip -d staydip -c "DELETE FROM price_snapshots WHERE listing_id IN (SELECT id FROM listings WHERE source = 'fixture'); DELETE FROM listings WHERE source = 'fixture';"
```

## Natural-language search

`POST /search` turns a plain-English request into structured filters with an LLM and returns
the matching deals. It also reports what it understood, and lists wishes it cannot filter on yet
(such as "pet friendly") instead of dropping them.

1. Create an API key at the [Anthropic Console](https://console.anthropic.com) and add
   `ANTHROPIC_API_KEY=...` to your `.env`. Restart the server.
2. Ingest some data first (`/search` only searches what you have already ingested), then:

```bash
curl -X POST localhost:8000/search -H 'content-type: application/json' \
  -d '{"query": "pet friendly motels in Austin under $80 on January 16", "source": "fixture"}'
```

Measure how accurate the parsing is with `python -m evals.run_parse_eval` (run from `backend/`).
Details, design notes, and limits are in [docs/natural-language-search.md](docs/natural-language-search.md).

## How it works

- `app/adapters/` — every data provider implements `LodgingSource` and returns `RawListing`s.
  The rest of the app never knows which provider it is talking to.
  - `fixture.py` — fake data with planted bargains (free, deterministic).
  - `google_hotels.py` — SerpApi's Google Hotels engine: pagination, price extraction,
    hotel/motel/rental classification, error handling that never leaks the API key.
  - `__init__.py` — `get_source()` is the registry. A new provider is one file plus one branch.
- `app/ingest.py` — upserts listings, appends a price snapshot (history is never overwritten),
  and skips metered sources whose data is still fresh.
- `app/scoring.py` — one SQL query: latest snapshot per listing, median price per
  (kind, star class) among the selected sources, and how far below that median each listing is.
- `app/main.py` — `/health`, `POST /ingest`, `GET /deals`; mounts the search router.
- `app/routes_search.py`, `app/nlq.py`, `app/nlq_prompt.py` — `POST /search`: the prompt and tool
  schema, the parser (structured output, validation, retry with feedback), and the route.
- `evals/` — a labeled set of 25 queries and a script that scores the parser's accuracy.
- `alembic/` — database migrations; `0001_initial_schema.py` creates `listings` and `price_snapshots`.

## Roadmap

1. [x] Vertical slice on synthetic data
2. [x] Real data adapter (Google Hotels via SerpApi) with quota protection
3. [x] Alembic migrations
4. [x] LLM query parsing ("quiet, pet-friendly, under $90") into structured filters
5. [ ] Review-risk agent plus a labeled eval set
6. [ ] pgvector semantic search
7. [ ] Next.js frontend, Langfuse tracing, scheduled snapshots and alerts, AWS deployment
