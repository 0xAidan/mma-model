"""Point-in-time rate blocks and heuristic pillars for public research."""

from __future__ import annotations

from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from mma_model.composites.pillars import PillarScores, pillars_from_rolling
from mma_model.composites.rolling import RollingProfile, rolling_profile_before_fight
from mma_model.db.models import Event, Fight, FightFighterStats
from mma_model.research.schema import Pillars, RateBlock


def _rate_block(window: str, profile: RollingProfile | None) -> RateBlock:
    if profile is None or profile.fights_count <= 0:
        return RateBlock(
            window=window,  # type: ignore[arg-type]
            fights_count=0,
            sig_str_landed_pm=None,
            sig_str_acc=None,
            td_avg_per_15=None,
            sub_att_per_15=None,
            ctrl_per_min=None,
        )
    return RateBlock(
        window=window,  # type: ignore[arg-type]
        fights_count=profile.fights_count,
        sig_str_landed_pm=profile.sig_str_landed_pm,
        sig_str_acc=profile.sig_str_acc,
        td_avg_per_15=profile.td_avg_per_15,
        sub_att_per_15=profile.sub_att_per_15,
        ctrl_per_min=profile.ctrl_per_min,
    )


def last_5_rates(session: Session, fighter_id: str, before_fight_id: str) -> RateBlock:
    profile = rolling_profile_before_fight(session, fighter_id, before_fight_id, last_n=5)
    return _rate_block("last_5", profile)


def last_5_profile(
    session: Session, fighter_id: str, before_fight_id: str
) -> RollingProfile | None:
    return rolling_profile_before_fight(session, fighter_id, before_fight_id, last_n=5)


def career_rates(session: Session, fighter_id: str, before_date: date | None) -> RateBlock:
    query = (
        select(FightFighterStats, Fight, Event)
        .join(Fight, FightFighterStats.fight_id == Fight.id)
        .join(Event, Fight.event_id == Event.id)
        .where(FightFighterStats.fighter_id == fighter_id)
    )
    if before_date is not None:
        query = query.where(Event.event_date < before_date)
    query = query.order_by(Event.event_date.desc())
    rows = session.execute(query).all()
    if not rows:
        return _rate_block("career", None)
    total_minutes = 0.0
    sig_l = 0
    sig_a = 0
    td_l = 0
    sub = 0
    ctrl = 0
    for stats, _fight, _event in rows:
        total_minutes += 15.0
        sig_l += stats.sig_str_landed
        sig_a += stats.sig_str_attempted
        td_l += stats.td_landed
        sub += stats.sub_att
        ctrl += stats.ctrl_seconds
    profile = RollingProfile(
        fighter_id=fighter_id,
        fights_count=len(rows),
        sig_str_landed_pm=sig_l / (total_minutes / 15.0) if total_minutes else 0.0,
        sig_str_acc=(sig_l / sig_a) if sig_a else 0.0,
        td_avg_per_15=td_l / (total_minutes / 15.0) if total_minutes else 0.0,
        sub_att_per_15=sub / (total_minutes / 15.0) if total_minutes else 0.0,
        ctrl_per_min=ctrl / total_minutes / 60.0 if total_minutes else 0.0,
    )
    return _rate_block("career", profile)


def pillars_for(
    current: RollingProfile | None, previous: RollingProfile | None
) -> Pillars:
    if current is None or current.fights_count <= 0:
        return Pillars(strike=None, grapple=None, pace=None, momentum=None)
    scores: PillarScores = pillars_from_rolling(current, previous)
    return Pillars(
        strike=scores.strike,
        grapple=scores.grapple,
        pace=scores.pace,
        momentum=scores.momentum,
    )


def recent_fight_rows(
    session: Session, fighter_id: str, *, before_date: date | None, limit: int = 5
) -> list[tuple[Fight, Event, str]]:
    """Return (fight, event, opponent_id) newest first."""
    query = (
        select(Fight, Event)
        .join(Event, Fight.event_id == Event.id)
        .where(or_(Fight.fighter_a_id == fighter_id, Fight.fighter_b_id == fighter_id))
    )
    if before_date is not None:
        query = query.where(Event.event_date < before_date)
    query = query.order_by(Event.event_date.desc()).limit(limit)
    out: list[tuple[Fight, Event, str]] = []
    for fight, event in session.execute(query):
        opponent_id = fight.fighter_b_id if fight.fighter_a_id == fighter_id else fight.fighter_a_id
        out.append((fight, event, opponent_id))
    return out
