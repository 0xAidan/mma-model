from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from mma_model.db.models import Event, Fight, FightFighterStats, Fighter
from mma_model.db.session import _attach_sqlite_listeners, create_all_for_tests
from mma_model.db.tables.odds import OddsEventRow, OddsQuote
from mma_model.research.forbidden import ForbiddenPublicFieldError, assert_public_payload
from mma_model.research.grades import grade_snapshot
from mma_model.research.publisher import ResearchPublishError, publish_research
from mma_model.research.schema import EventCardDocument
from tests.publish.helpers import seed_prediction


PUBLISHED = datetime(2026, 8, 24, 16, 0, tzinfo=UTC)


def _session(tmp_path: Path) -> tuple[Session, object]:
    engine = create_engine(f"sqlite:///{tmp_path / 'research.db'}", future=True)
    _attach_sqlite_listeners(engine)
    create_all_for_tests(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    return factory(), engine


def _seed_card(session: Session) -> None:
    session.add_all(
        [
            Fighter(id="fa", name="Alex Rivera", nickname="Low Tide", stance="Orthodox"),
            Fighter(id="fb", name="Jordan Hale", nickname="Fence", stance="Southpaw"),
            Event(
                id="evt-prior",
                name="UFC Prior",
                event_date=date(2026, 4, 11),
                location="Austin",
            ),
            Event(
                id="evt-next",
                name="UFC Next",
                event_date=date(2026, 9, 13),
                location="Las Vegas",
            ),
            Fight(
                id="fight-prior",
                event_id="evt-prior",
                fighter_a_id="fa",
                fighter_b_id="fb",
                winner_id="fa",
                weight_class="Welterweight",
                method="Decision",
                detail_ingested=True,
            ),
            Fight(
                id="fight-next",
                event_id="evt-next",
                fighter_a_id="fa",
                fighter_b_id="fb",
                weight_class="Welterweight",
                detail_ingested=False,
            ),
            FightFighterStats(
                fight_id="fight-prior",
                fighter_id="fa",
                sig_str_landed=48,
                sig_str_attempted=100,
                td_landed=1,
                td_attempted=2,
                sub_att=0,
                ctrl_seconds=120,
            ),
            FightFighterStats(
                fight_id="fight-prior",
                fighter_id="fb",
                sig_str_landed=30,
                sig_str_attempted=90,
                td_landed=3,
                td_attempted=5,
                sub_att=1,
                ctrl_seconds=240,
            ),
        ]
    )
    session.flush()
    seed_prediction(session, bout_id="fight-next", event_id="evt-next", p50=0.62)
    session.add(
        OddsEventRow(
            id="oe-1",
            provider="the_odds_api",
            external_event_id="ext-1",
            sport_key="mma_mixed_martial_arts",
            home_team="Alex Rivera",
            away_team="Jordan Hale",
            commence_time=datetime(2026, 9, 13, 3, 0, tzinfo=UTC),
        )
    )
    session.add(
        OddsQuote(
            dedupe_key="dq-open-a",
            dedupe_version=2,
            provider="the_odds_api",
            bookmaker_key="pinnacle",
            bookmaker_title="Pinnacle",
            region="us",
            event_id="oe-1",
            external_event_id="ext-1",
            market_family="moneyline",
            provider_market_key="h2h",
            outcome_key="fighter_a",
            outcome_label="Alex Rivera",
            line_point=None,
            price_decimal=1.8,
            availability="available",
            observed_at=datetime(2026, 8, 18, 12, 0, tzinfo=UTC),
            source_updated_at=None,
            commence_time=datetime(2026, 9, 13, 3, 0, tzinfo=UTC),
            snapshot_at=datetime(2026, 8, 18, 12, 0, tzinfo=UTC),
            raw_ref="r-open-a",
        )
    )
    session.add(
        OddsQuote(
            dedupe_key="dq-late-a",
            dedupe_version=2,
            provider="the_odds_api",
            bookmaker_key="pinnacle",
            bookmaker_title="Pinnacle",
            region="us",
            event_id="oe-1",
            external_event_id="ext-1",
            market_family="moneyline",
            provider_market_key="h2h",
            outcome_key="fighter_a",
            outcome_label="Alex Rivera",
            line_point=None,
            price_decimal=1.9,
            availability="available",
            observed_at=datetime(2026, 8, 24, 15, 40, tzinfo=UTC),
            source_updated_at=None,
            commence_time=datetime(2026, 9, 13, 3, 0, tzinfo=UTC),
            snapshot_at=datetime(2026, 8, 24, 15, 40, tzinfo=UTC),
            raw_ref="r-late-a",
        )
    )
    session.commit()


def test_forbidden_keys_are_rejected() -> None:
    try:
        assert_public_payload({"model_win_prob": 0.6, "primary_state": "no_bet"})
    except ForbiddenPublicFieldError as exc:
        assert "primary_state" in str(exc)
    else:
        raise AssertionError("expected ForbiddenPublicFieldError")


def test_publish_writes_card_without_pick_fields(tmp_path: Path) -> None:
    session, engine = _session(tmp_path)
    try:
        _seed_card(session)
        card = publish_research(
            session,
            output_root=tmp_path / "out",
            event_id="evt-next",
            snapshot_id="snap-test",
            published_at=PUBLISHED,
        )
        assert card.event_id == "evt-next"
        assert card.bouts[0].fighter_a.model_win_prob == 0.62
        assert card.bouts[0].fighter_a.books[0].bookmaker_key == "pinnacle"
        assert card.bouts[0].fighter_a.rates_last_5.fights_count == 1
        payload = json.loads((tmp_path / "out" / "upcoming-card.json").read_text())
        assert_public_payload(payload)
        EventCardDocument.model_validate(payload)
        assert "primary_state" not in json.dumps(payload)
        assert (tmp_path / "out" / "fighters" / "fa.json").exists()
    finally:
        session.close()
        engine.dispose()


def test_grade_does_not_rewrite_frozen_card(tmp_path: Path) -> None:
    session, engine = _session(tmp_path)
    try:
        _seed_card(session)
        publish_research(
            session,
            output_root=tmp_path / "out",
            event_id="evt-next",
            snapshot_id="snap-test",
            published_at=PUBLISHED,
        )
        card_path = tmp_path / "out" / "snapshots" / "snap-test" / "card.json"
        before = card_path.read_bytes()
        document = grade_snapshot(
            session,
            output_root=tmp_path / "out",
            snapshot_id="snap-test",
        )
        assert card_path.read_bytes() == before
        assert document.grades[0].model_side == "a"
        assert document.grades[0].clv is not None
        index = json.loads((tmp_path / "out" / "archive-index.json").read_text())
        assert index["snapshots"][0]["graded"] is True
    finally:
        session.close()
        engine.dispose()


def test_republish_same_snapshot_is_rejected(tmp_path: Path) -> None:
    session, engine = _session(tmp_path)
    try:
        _seed_card(session)
        publish_research(
            session,
            output_root=tmp_path / "out",
            event_id="evt-next",
            snapshot_id="snap-test",
            published_at=PUBLISHED,
        )
        try:
            publish_research(
                session,
                output_root=tmp_path / "out",
                event_id="evt-next",
                snapshot_id="snap-test",
                published_at=PUBLISHED,
            )
        except ResearchPublishError as exc:
            assert "immutable" in str(exc)
        else:
            raise AssertionError("expected ResearchPublishError")
    finally:
        session.close()
        engine.dispose()
