"""Scoring for the query-parsing eval. Pure Python so it is easy to test.

A parser is anything callable as parse(query, today) that returns an object with the filter
attributes (city, stay_date, kinds, max_price, min_star, max_star, min_discount, unsupported).
"""

FIELDS = (
    "city",
    "stay_date",
    "kinds",
    "max_price",
    "min_star",
    "max_star",
    "min_discount",
    "unsupported",
)


def _city(value):
    return value.strip().casefold() if value else None


def _number(value):
    return None if value is None else float(value)


def compare(expected: dict, actual) -> dict[str, bool]:
    """Which fields did the parser get right? Omitted expected fields mean 'should be empty'."""
    actual_date = actual.stay_date.isoformat() if actual.stay_date else None
    return {
        "city": _city(expected.get("city")) == _city(actual.city),
        "stay_date": expected.get("stay_date") == actual_date,
        "kinds": set(expected.get("kinds", [])) == set(actual.kinds),
        "max_price": _number(expected.get("max_price")) == _number(actual.max_price),
        "min_star": expected.get("min_star") == actual.min_star,
        "max_star": expected.get("max_star") == actual.max_star,
        "min_discount": _number(expected.get("min_discount")) == _number(actual.min_discount),
        # We only check that unsupported wishes were noticed, not how they were phrased.
        "unsupported": bool(expected.get("has_unsupported", False)) == bool(actual.unsupported),
    }


def _as_dict(obj) -> dict:
    dump = getattr(obj, "model_dump", None)
    return dump(mode="json") if dump else dict(vars(obj))


def evaluate(parse, cases: list[dict], today) -> dict:
    results = []
    for case in cases:
        entry = {"query": case["query"], "expected": case["expected"]}
        try:
            actual = parse(case["query"], today)
        except Exception as exc:  # any failure counts as a miss
            entry["error"] = f"{type(exc).__name__}: {exc}"
            entry["fields"] = {field: False for field in FIELDS}
        else:
            entry["actual"] = _as_dict(actual)
            entry["fields"] = compare(case["expected"], actual)
        entry["correct"] = all(entry["fields"].values())
        results.append(entry)

    total = len(results)
    return {
        "cases": total,
        "exact_match": sum(r["correct"] for r in results) / total,
        "by_field": {f: sum(r["fields"][f] for r in results) / total for f in FIELDS},
        "errors": sum("error" in r for r in results),
        "results": results,
    }


def format_summary(model: str, report: dict) -> str:
    lines = [
        f"Model: {model}",
        f"  Cases: {report['cases']}   Exact match: {report['exact_match']:.0%}   "
        f"Errors: {report['errors']}",
        "  Accuracy by field:",
    ]
    lines += [f"    {field:<13}{score:.0%}" for field, score in report["by_field"].items()]

    misses = [r for r in report["results"] if not r["correct"]]
    if misses:
        lines.append("  Misses:")
    for miss in misses:
        wrong = [f for f, ok in miss["fields"].items() if not ok]
        lines.append(f"    - {miss['query']!r}: wrong {', '.join(wrong)}")
        if "error" in miss:
            lines.append(f"        {miss['error']}")
        else:
            lines.append(f"        expected {miss['expected']}")
            lines.append(f"        got      {miss['actual']}")
    return "\n".join(lines)
