"""Unit tests for the query parser. The model is faked, so these cost nothing and need no database."""

from datetime import date
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from app.nlq import AnthropicQueryParser, ParseError, ParserUnavailable
from app.nlq_prompt import TOOL

TODAY = date(2027, 1, 11)  # a Monday


def tool_response(**filters):
    block = SimpleNamespace(type="tool_use", id="toolu_1", name=TOOL["name"], input=filters)
    return SimpleNamespace(content=[block])


class FakeClient:
    """Stands in for anthropic.Anthropic and records every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def parser(client, **kwargs):
    return AnthropicQueryParser(client, "test-model", **kwargs)


def test_returns_validated_filters():
    client = FakeClient(
        tool_response(city=" Austin ", stay_date="2027-01-16", kinds=["motel", "motel"], max_price=80)
    )
    filters = parser(client).parse("motels in Austin under $80 saturday", TODAY)

    assert filters.city == "Austin"
    assert filters.stay_date == date(2027, 1, 16)
    assert filters.kinds == ["motel"]  # duplicates removed
    assert filters.max_price == 80
    assert filters.unsupported == []


def test_request_forces_the_tool_and_includes_the_calendar():
    client = FakeClient(tool_response())
    parser(client).parse("find me a motel", TODAY)

    call = client.calls[0]
    assert call["model"] == "test-model"
    assert call["tools"] == [TOOL]
    assert call["tool_choice"] == {"type": "tool", "name": TOOL["name"]}
    assert "Monday 2027-01-11 (today)" in call["system"]
    assert "Saturday 2027-01-16" in call["system"]
    assert call["messages"][0]["content"] == "<query>find me a motel</query>"


def test_unknown_fields_are_allowed_and_unsupported_wishes_are_kept():
    client = FakeClient(
        tool_response(city="Austin", unsupported=["pet friendly", "near the beach"])
    )
    filters = parser(client).parse("pet friendly place near the beach in Austin", TODAY)
    assert filters.unsupported == ["pet friendly", "near the beach"]
    assert filters.stay_date is None


def test_nothing_extracted_is_not_an_error():
    filters = parser(FakeClient(tool_response())).parse("write me a poem", TODAY)
    assert filters.city is None and filters.stay_date is None and filters.kinds == []


def test_retries_with_feedback_when_output_is_invalid():
    client = FakeClient(
        tool_response(city="Austin", stay_date="2027-01-16", max_star=9),
        tool_response(city="Austin", stay_date="2027-01-16", max_star=4),
    )
    filters = parser(client).parse("up to 4 star hotels in Austin on the 16th", TODAY)

    assert filters.max_star == 4
    assert len(client.calls) == 2
    feedback = client.calls[1]["messages"][-1]["content"][0]
    assert feedback["type"] == "tool_result"
    assert feedback["tool_use_id"] == "toolu_1"
    assert feedback["is_error"] is True
    assert "max_star" in feedback["content"]


def test_gives_up_after_max_attempts():
    bad = tool_response(city="Austin", max_star=9)
    client = FakeClient(bad, bad)
    with pytest.raises(ParseError):
        parser(client).parse("whatever", TODAY)
    assert len(client.calls) == 2


def test_dates_in_the_past_are_rejected_with_feedback():
    client = FakeClient(
        tool_response(city="Austin", stay_date="2027-01-05"),
        tool_response(city="Austin", stay_date="2027-01-18"),
    )
    filters = parser(client).parse("a hotel in Austin on the 18th", TODAY)

    assert filters.stay_date == date(2027, 1, 18)
    assert "past" in client.calls[1]["messages"][-1]["content"][0]["content"]


def test_dates_more_than_a_year_out_are_rejected():
    bad = tool_response(city="Austin", stay_date="2028-03-01")
    with pytest.raises(ParseError):
        parser(FakeClient(bad, bad)).parse("a hotel in Austin in March", TODAY)


def test_star_range_must_be_ordered():
    bad = tool_response(city="Austin", min_star=4, max_star=2)
    with pytest.raises(ParseError):
        parser(FakeClient(bad, bad)).parse("whatever", TODAY)


def test_api_failures_become_parser_unavailable():
    error = anthropic.APIConnectionError(
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    )
    with pytest.raises(ParserUnavailable):
        parser(FakeClient(error)).parse("motels in Austin tonight", TODAY)
