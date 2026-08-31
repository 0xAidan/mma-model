"""Build public_research documents from UFC Stats tables + optional odds/preds."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from mma_model.db.models import Event, Fight, Fighter
from mma_model.db.tables.recommendations import Prediction
from mma_model.research.constants import PUBLIC_SOURCES
from mma_model.research.odds_attach import (
    consensus,
    latest_books_for_fighter,
    load_bout_quotes,
    opening_line,
)
from mma_model.research.rates import (
    career_rates,
    last_5_profile,
    last_5_rates,
    pillars_for,
    recent_fight_rows,
)
from mma_model.research.schema import (
    BoutRow,
    BoutSide,
    EventCardDocument,
    FighterDocument,
    MethodMix,
    RecentBout,
    optional_known,
)


class ResearchBuildError(ValueError):
    """No publishable event or required identity is missing."""


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _as_date(value: date | datetime | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    return value


def select_event(session: Session, event_id: str | None) -> Event:
    if event_id:
        event = session.get(Event, event_id)
        if event is None:
            raise ResearchBuildError(f"event not found: {event_id}")
        return event
    today = datetime.now(UTC).date()
    upcoming = session.scalar(
        select(Event)
        .where(Event.event_date >= today)
        .order_by(Event.event_date.asc())
    )
    if upcoming is not None:
        return upcoming
    latest = session.scalar(select(Event).order_by(Event.event_date.desc()))
    if latest is None:
        raise ResearchBuildError("no events in database")
    return latest


def _model_win_probs(session: Session, fight_id: str) -> tuple[float | None, float | None]:
    rows = session.execute(
        select(Prediction)
        .where(Prediction.bout_id == fight_id)
        .where(Prediction.market_family == "moneyline")
        .order_by(Prediction.published_at.desc())
    ).scalars().all()
    a_prob: float | None = None
    b_prob: float | None = None
    for row in rows:
        if row.outcome_key == "fighter_a" and a_prob is None:
            a_prob = row.p50
        if row.outcome_key == "fighter_b" and b_prob is None:
            b_prob = row.p50
    return a_prob, b_prob


def _model_hash(session: Session, fight_id: str) -> str | None:
    row = session.scalar(
        select(Prediction)
        .where(Prediction.bout_id == fight_id)
        .order_by(Prediction.published_at.desc())
    )
    return row.model_hash if row is not None else None


def _empty_method_mix() -> MethodMix:
    return MethodMix(ko_tko=None, submission=None, decision=None)


def _side(
    *,
    fighter: Fighter,
    model_win_prob: float | None,
    books: tuple,
    rates,
    pillars,
) -> BoutSide:
    implied = consensus(books)
    delta = None
    if model_win_prob is not None and implied is not None:
        delta = model_win_prob - implied
    return BoutSide(
        fighter_id=fighter.id,
        display_name=fighter.name,
        model_win_prob=model_win_prob,
        consensus_implied_prob=implied,
        delta=delta,
        method_mix=_empty_method_mix(),
        pillars=pillars,
        rates_last_5=rates,
        books=books,
    )


def build_event_card(
    session: Session,
    *,
    event: Event,
    published_at: datetime,
) -> EventCardDocument:
    fights = list(
        session.execute(select(Fight).where(Fight.event_id == event.id)).scalars().all()
    )
    published = _iso(published_at)
    bouts: list[BoutRow] = []
    for fight in fights:
        fighter_a = session.get(Fighter, fight.fighter_a_id)
        fighter_b = session.get(Fighter, fight.fighter_b_id)
        if fighter_a is None or fighter_b is None:
            raise ResearchBuildError(f"missing fighter on bout {fight.id}")
        quotes = load_bout_quotes(session, fighter_a.name, fighter_b.name)
        books_a = latest_books_for_fighter(quotes, fighter_a.name)
        books_b = latest_books_for_fighter(quotes, fighter_b.name)
        model_a, model_b = _model_win_probs(session, fight.id)
        profile_a = last_5_profile(session, fighter_a.id, fight.id)
        profile_b = last_5_profile(session, fighter_b.id, fight.id)
        bouts.append(
            BoutRow(
                bout_id=fight.id,
                weight_class=optional_known(fight.weight_class),
                published_at=published,
                model_hash=_model_hash(session, fight.id),
                opening=opening_line(quotes, fighter_a.name, fighter_b.name),
                fighter_a=_side(
                    fighter=fighter_a,
                    model_win_prob=model_a,
                    books=books_a,
                    rates=last_5_rates(session, fighter_a.id, fight.id),
                    pillars=pillars_for(profile_a, None),
                ),
                fighter_b=_side(
                    fighter=fighter_b,
                    model_win_prob=model_b,
                    books=books_b,
                    rates=last_5_rates(session, fighter_b.id, fight.id),
                    pillars=pillars_for(profile_b, None),
                ),
            )
        )
    event_date = optional_known(
        event.event_date.isoformat() if event.event_date is not None else None
    )
    return EventCardDocument(
        event_id=event.id,
        title=event.name,
        event_date=event_date,
        location=optional_known(event.location),
        as_of=published,
        fixture=False,
        sources=PUBLIC_SOURCES,
        bouts=tuple(bouts),
    )


def _bout_result(fight: Fight, fighter_id: str) -> str:
    if fight.winner_id is None:
        return "unknown"
    if fight.winner_id == fighter_id:
        return "win"
    return "loss"


def build_fighter_document(
    session: Session,
    fighter: Fighter,
    *,
    before_date: date | None,
    before_fight_id: str,
) -> FighterDocument:
    profile = last_5_profile(session, fighter.id, before_fight_id)
    recent: list[RecentBout] = []
    for fight, event, opponent_id in recent_fight_rows(
        session, fighter.id, before_date=before_date, limit=5
    ):
        opponent = session.get(Fighter, opponent_id)
        recent.append(
            RecentBout(
                bout_id=fight.id,
                event_title=event.name,
                event_date=optional_known(
                    event.event_date.isoformat() if event.event_date else None
                ),
                opponent_id=opponent_id,
                opponent_name=opponent.name if opponent is not None else opponent_id,
                result=_bout_result(fight, fighter.id),  # type: ignore[arg-type]
                method=optional_known(fight.method),
            )
        )
    return FighterDocument(
        fighter_id=fighter.id,
        display_name=fighter.name,
        nickname=optional_known(fighter.nickname),
        stance=optional_known(fighter.stance),
        reach_in=fighter.reach_in,
        height_in=fighter.height_in,
        rates_career=career_rates(session, fighter.id, before_date),
        rates_last_5=last_5_rates(session, fighter.id, before_fight_id),
        pillars=pillars_for(profile, None),
        recent_bouts=tuple(recent),
        sources=PUBLIC_SOURCES,
    )


def fighters_for_card(session: Session, card: EventCardDocument) -> list[FighterDocument]:
    docs: list[FighterDocument] = []
    seen: set[str] = set()
    event_date = _as_date(
        date.fromisoformat(card.event_date.value)
        if card.event_date.value
        else None
    )
    for bout in card.bouts:
        for side in (bout.fighter_a, bout.fighter_b):
            if side.fighter_id in seen:
                continue
            seen.add(side.fighter_id)
            fighter = session.get(Fighter, side.fighter_id)
            if fighter is None:
                continue
            docs.append(
                build_fighter_document(
                    session,
                    fighter,
                    before_date=event_date,
                    before_fight_id=bout.bout_id,
                )
            )
    return docs
