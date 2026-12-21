# Natural-language search

`POST /search` takes a plain-English request, turns it into structured filters with an LLM,
and returns the matching deals.

```bash
curl -X POST localhost:8000/search -H 'content-type: application/json' \
  -d '{"query": "pet friendly motels in Austin under $80 on January 16"}'
```

```json
{
  "filters": {
    "city": "Austin",
    "stay_date": "2027-01-16",
    "kinds": ["motel"],
    "max_price": 80.0,
    "unsupported": ["pet friendly"],
    "notes": null
  },
  "deals": [ ... ]
}
```

The response always includes `filters`, what the app understood, so a client can show it
("Showing motels in Austin under $80 for Jan 16") and say what it could not filter on.

## Setup

1. Create an API key in the [Anthropic Console](https://console.anthropic.com). API access is
   billed separately from a Claude.ai subscription, so check the console for credits.
2. Add it to `.env` in the repo root: `ANTHROPIC_API_KEY=...` (optionally `PARSER_MODEL=...`).
3. Restart the server. Without a key, `/search` returns 503 with a message saying so.

`/search` only searches data you have already ingested. If you have not ingested that city
and night, it returns an empty list. It never spends SerpApi searches.

## How it works

- **Structured output through a forced tool call.** The model must answer by calling
  `set_search_filters`, so the response is JSON that matches a schema, not prose to parse.
- **Validated like any untrusted input.** Pydantic checks types and ranges, and extra checks
  reject dates in the past or more than a year out and star ranges that make no sense.
- **Retry with feedback.** If validation fails, the model is shown what was wrong and gets one
  more try. After that the request fails with a 422 and a readable message.
- **A calendar in the prompt.** Models are unreliable at "what date is next Friday", so the prompt
  lists the next three weeks with their weekday names.
- **Honest about what it cannot do.** The database has no amenities or ratings yet. Wishes like
  "pet friendly" or "quiet" go into `unsupported` instead of being dropped or invented as filters.
- **The query is data, not instructions.** The prompt says so, and the model can only emit this
  fixed schema. Filters reach the database as bound parameters, never as SQL text.
- **Filters apply after the price baseline.** "Cheap" means cheap compared with similar
  places, so a price cap must not change those comparisons. Kind, star and price filters are
  applied to the results only. See the comment in `scoring.py`.

## Known limits

- One night per search. A range uses its first night (and says so in `notes`).
- The city is matched as text, exactly as it was ingested (`Austin`, not `Austin, TX`).
- Star filters leave out rentals, which have no star class.
- Missing city or date returns a 422 explaining what is missing.

## Measuring accuracy

```bash
cd backend
python -m evals.run_parse_eval
python -m evals.run_parse_eval --model claude-haiku-5-5 --model claude-sonnet-5-5   # compare models
```

25 queries in `backend/evals/parse_cases.json` are run against the real model with a fixed
"today" (Monday 2027-01-11). The script prints exact-match accuracy overall and per field,
lists every miss with expected versus actual, and saves `evals/last_run.json`. Run it whenever
you change the prompt or model, and add a case whenever you find a query that fails.
