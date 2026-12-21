from datetime import date
from functools import lru_cache

import anthropic
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.adapters import AVAILABLE_SOURCES
from app.config import settings
from app.db import get_session
from app.nlq import (
    AnthropicQueryParser,
    ParseError,
    ParserUnavailable,
    QueryParser,
    SearchFilters,
)
from app.schemas import DealOut
from app.scoring import find_deals

router = APIRouter()

DEFAULT_MIN_DISCOUNT = 0.2


class SearchIn(BaseModel):
    query: str = Field(min_length=3, max_length=300, examples=["motels in Austin under $80 this Saturday"])
    source: str | None = None  # same meaning as on GET /deals


class SearchOut(BaseModel):
    filters: SearchFilters  # what we understood, so the caller can show or correct it
    deals: list[DealOut]


@lru_cache(maxsize=1)
def _anthropic_client(api_key: str) -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=20.0)


def get_parser() -> QueryParser:
    if not settings.anthropic_api_key:
        raise HTTPException(
            status_code=503,
            detail="Natural-language search needs ANTHROPIC_API_KEY set in your .env file",
        )
    return AnthropicQueryParser(
        _anthropic_client(settings.anthropic_api_key), settings.parser_model
    )


@router.post("/search", response_model=SearchOut)
def search(
    body: SearchIn,
    parser: QueryParser = Depends(get_parser),
    session: Session = Depends(get_session),
):
    if body.source is not None and body.source not in AVAILABLE_SOURCES:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown source: {body.source}. Available: {', '.join(AVAILABLE_SOURCES)}",
        )

    try:
        filters = parser.parse(body.query, today=date.today())
    except ParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ParserUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    missing = [
        label
        for label, value in (("city", filters.city), ("date", filters.stay_date))
        if value is None
    ]
    if missing:
        raise HTTPException(
            status_code=422,
            detail={
                "message": (
                    f"I couldn't tell the {' and '.join(missing)} from your search. Try "
                    "something like: motels in Austin under $80 this Saturday"
                ),
                "filters": filters.model_dump(mode="json"),
            },
        )

    deals = find_deals(
        session,
        filters.city,
        filters.stay_date,
        min_discount=filters.min_discount or DEFAULT_MIN_DISCOUNT,
        source=body.source,
        kinds=filters.kinds or None,
        min_star=filters.min_star,
        max_star=filters.max_star,
        max_price=filters.max_price,
    )
    return SearchOut(filters=filters, deals=deals)
