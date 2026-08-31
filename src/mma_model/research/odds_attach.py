"""Attach matched book quotes to a bout without inventing prices."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mma_model.db.tables.odds import OddsEventRow, OddsQuote
from mma_model.research.schema import BookQuote, OpeningLine
from mma_model.value.odds import decimal_to_american, decimal_to_implied_prob


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        return value.isoformat() + "Z"
    return value.isoformat().replace("+00:00", "Z")


def _name_key(value: str) -> str:
    return " ".join(value.casefold().split())


def find_odds_event_id(
    session: Session, fighter_a_name: str, fighter_b_name: str
) -> str | None:
    a_key = _name_key(fighter_a_name)
    b_key = _name_key(fighter_b_name)
    rows = session.execute(select(OddsEventRow)).scalars().all()
    for row in rows:
        home = _name_key(row.home_team)
        away = _name_key(row.away_team)
        if {home, away} == {a_key, b_key}:
            return row.id
    return None


def quotes_for_event(session: Session, odds_event_id: str) -> list[OddsQuote]:
    return list(
        session.execute(
            select(OddsQuote)
            .where(OddsQuote.event_id == odds_event_id)
            .where(OddsQuote.market_family == "moneyline")
            .where(OddsQuote.availability == "available")
            .order_by(OddsQuote.observed_at.asc())
        )
        .scalars()
        .all()
    )


def _matches_fighter(quote: OddsQuote, fighter_name: str) -> bool:
    return _name_key(quote.outcome_label) == _name_key(fighter_name)


def latest_books_for_fighter(
    quotes: list[OddsQuote], fighter_name: str
) -> tuple[BookQuote, ...]:
    latest: dict[str, OddsQuote] = {}
    for quote in quotes:
        if not _matches_fighter(quote, fighter_name):
            continue
        latest[quote.bookmaker_key] = quote
    books: list[BookQuote] = []
    for quote in latest.values():
        implied = decimal_to_implied_prob(quote.price_decimal)
        books.append(
            BookQuote(
                bookmaker_key=quote.bookmaker_key,
                bookmaker_title=quote.bookmaker_title,
                implied_prob=implied,
                decimal_odds=quote.price_decimal,
                american_odds=decimal_to_american(quote.price_decimal),
                observed_at=_iso(quote.observed_at),
            )
        )
    books.sort(key=lambda item: item.bookmaker_key)
    return tuple(books)


def opening_line(
    quotes: list[OddsQuote], fighter_a_name: str, fighter_b_name: str
) -> OpeningLine:
    if not quotes:
        return OpeningLine(
            fighter_a_implied=None, fighter_b_implied=None, observed_at=None
        )
    first_at = min(quote.observed_at for quote in quotes)
    first = [quote for quote in quotes if quote.observed_at == first_at]
    a_implied: float | None = None
    b_implied: float | None = None
    for quote in first:
        implied = decimal_to_implied_prob(quote.price_decimal)
        if _matches_fighter(quote, fighter_a_name) and a_implied is None:
            a_implied = implied
        if _matches_fighter(quote, fighter_b_name) and b_implied is None:
            b_implied = implied
    return OpeningLine(
        fighter_a_implied=a_implied,
        fighter_b_implied=b_implied,
        observed_at=_iso(first_at),
    )


def consensus(books: tuple[BookQuote, ...]) -> float | None:
    if not books:
        return None
    return sum(book.implied_prob for book in books) / len(books)


def load_bout_quotes(
    session: Session, fighter_a_name: str, fighter_b_name: str
) -> list[OddsQuote]:
    odds_event_id = find_odds_event_id(session, fighter_a_name, fighter_b_name)
    if odds_event_id is None:
        return []
    return quotes_for_event(session, odds_event_id)


def odds_event_count(session: Session) -> int:
    return int(session.scalar(select(func.count()).select_from(OddsEventRow)) or 0)
