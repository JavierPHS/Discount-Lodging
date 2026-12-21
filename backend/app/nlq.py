"""Turn a plain-English lodging query into validated search filters using an LLM.

The model is forced to answer through a tool call (structured output). Whatever it returns is
then validated like any untrusted input; if it is invalid, the model is told what was wrong and
gets one more try.
"""

from datetime import date, timedelta
from typing import Literal, Protocol

import anthropic
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from app.nlq_prompt import TOOL, build_system_prompt

MAX_DAYS_AHEAD = 365

Kind = Literal["hotel", "motel", "rental"]


class ParseError(Exception):
    """The query couldn't be turned into valid filters."""


class ParserUnavailable(Exception):
    """The language model service failed (network, quota, bad key)."""


class FilterProblem(ValueError):
    """The model returned filters that are well-formed but make no sense."""


class SearchFilters(BaseModel):
    city: str | None = None
    stay_date: date | None = None
    kinds: list[Kind] = Field(default_factory=list)  # empty means any kind
    min_star: int | None = Field(default=None, ge=1, le=5)
    max_star: int | None = Field(default=None, ge=1, le=5)
    max_price: float | None = Field(default=None, gt=0)
    min_discount: float | None = Field(default=None, gt=0, lt=1)
    unsupported: list[str] = Field(default_factory=list)  # wishes we can't filter on yet
    notes: str | None = None  # assumptions the parser made, shown to the user

    @field_validator("city", "notes", mode="before")
    @classmethod
    def blank_to_none(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("kinds", "unsupported", mode="before")
    @classmethod
    def null_to_empty_list(cls, value):
        return [] if value is None else value

    @field_validator("kinds", mode="after")
    @classmethod
    def dedupe_kinds(cls, value):
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def star_range_is_ordered(self):
        if (
            self.min_star is not None
            and self.max_star is not None
            and self.min_star > self.max_star
        ):
            raise ValueError("min_star cannot be greater than max_star")
        return self


def check_dates(filters: SearchFilters, today: date) -> None:
    if filters.stay_date is None:
        return
    if filters.stay_date < today:
        raise FilterProblem(f"stay_date {filters.stay_date} is in the past; today is {today}")
    if filters.stay_date > today + timedelta(days=MAX_DAYS_AHEAD):
        raise FilterProblem(
            f"stay_date {filters.stay_date} is more than {MAX_DAYS_AHEAD} days after today ({today})"
        )


def describe(exc: ValueError) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(
            f"{'.'.join(str(part) for part in err['loc']) or 'filters'}: {err['msg']}"
            for err in exc.errors()
        )
    return str(exc)


class QueryParser(Protocol):
    def parse(self, query: str, today: date) -> SearchFilters: ...


class AnthropicQueryParser:
    def __init__(self, client: anthropic.Anthropic, model: str, max_attempts: int = 2):
        self.client = client
        self.model = model
        self.max_attempts = max_attempts

    def parse(self, query: str, today: date) -> SearchFilters:
        system = build_system_prompt(today)
        messages: list[dict] = [{"role": "user", "content": f"<query>{query}</query>"}]
        problem = "no attempt was made"

        for _ in range(self.max_attempts):
            response = self._call(system, messages)
            tool_use = next((b for b in response.content if b.type == "tool_use"), None)
            if tool_use is None:
                raise ParseError("The language model did not return any filters.")

            try:
                filters = SearchFilters.model_validate(tool_use.input)
                check_dates(filters, today)
                return filters
            except ValueError as exc:  # pydantic's ValidationError is a ValueError too
                problem = describe(exc)
                # Show the model its mistake and let it correct it.
                messages.append({"role": "assistant", "content": response.content})
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": tool_use.id,
                                "is_error": True,
                                "content": (
                                    f"Those filters were rejected: {problem}. "
                                    "Call set_search_filters again with corrected values."
                                ),
                            }
                        ],
                    }
                )

        raise ParseError(f"Couldn't turn that into a valid search ({problem}). Try rephrasing.")

    def _call(self, system: str, messages: list[dict]):
        try:
            return self.client.messages.create(
                model=self.model,
                max_tokens=600,
                temperature=0,
                system=system,
                tools=[TOOL],
                tool_choice={"type": "tool", "name": TOOL["name"]},
                messages=list(messages),  # a snapshot, so later appends don't alter this call
            )
        except anthropic.APIError as exc:
            status = getattr(exc, "status_code", None)
            detail = f", HTTP {status}" if status else ""
            raise ParserUnavailable(
                f"The language model request failed ({type(exc).__name__}{detail})"
            ) from None
