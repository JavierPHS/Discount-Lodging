"""Measure how well the LLM turns plain-English queries into the right search filters.

Calls the real Anthropic API: 25 short requests per model, well under a dollar. Run from backend/:

    python -m evals.run_parse_eval
    python -m evals.run_parse_eval --model claude-haiku-5-5 --model claude-sonnet-5-5

Results are printed and saved to evals/last_run.json. Commit that file when you want a record
of how accurate the parser was at a given point.
"""

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import anthropic

from app.config import settings
from app.nlq import AnthropicQueryParser
from evals.scoring import evaluate, format_summary

# A fixed "today" (a Monday) so that "this Saturday" has exactly one right answer.
TODAY = date(2027, 1, 11)
HERE = Path(__file__).parent


def main() -> None:
    arg_parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    arg_parser.add_argument(
        "--model",
        action="append",
        help="Model to evaluate. Repeat to compare several. Defaults to PARSER_MODEL.",
    )
    args = arg_parser.parse_args()

    if not settings.anthropic_api_key:
        sys.exit("Set ANTHROPIC_API_KEY in your .env file first.")

    cases = json.loads((HERE / "parse_cases.json").read_text(encoding="utf-8"))
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

    output = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "today_used": TODAY.isoformat(),
        "models": {},
    }
    for model in args.model or [settings.parser_model]:
        report = evaluate(AnthropicQueryParser(client, model).parse, cases, TODAY)
        print(format_summary(model, report), end="\n\n")
        output["models"][model] = report

    path = HERE / "last_run.json"
    path.write_text(json.dumps(output, indent=2, default=str), encoding="utf-8")
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
