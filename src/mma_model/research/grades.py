"""Append grades beside a frozen snapshot. Never rewrite card.json."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from mma_model.db.models import Fight
from mma_model.research.constants import GRADES_JSON
from mma_model.research.forbidden import assert_public_payload
from mma_model.research.odds_attach import consensus, latest_books_for_fighter, load_bout_quotes
from mma_model.research.publisher import (
    ResearchPublishError,
    load_frozen_card,
    snapshot_card_path,
    upsert_index_entry,
)
from mma_model.research.schema import (
    ArchiveIndexEntry,
    ArchiveSnapshotDocument,
    BoutGrade,
)


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def grade_snapshot(
    session: Session,
    *,
    output_root: Path | str,
    snapshot_id: str,
    graded_at: datetime | None = None,
) -> ArchiveSnapshotDocument:
    root = Path(output_root)
    card_path = snapshot_card_path(root, snapshot_id)
    if not card_path.exists():
        raise ResearchPublishError(f"missing frozen card for snapshot {snapshot_id}")
    original_bytes = card_path.read_bytes()
    card = load_frozen_card(root, snapshot_id)
    grades: list[BoutGrade] = []
    clv_values: list[float] = []
    for bout in card.bouts:
        fight = session.get(Fight, bout.bout_id)
        winner_id = fight.winner_id if fight is not None else None
        model_side = None
        a_prob = bout.fighter_a.model_win_prob
        b_prob = bout.fighter_b.model_win_prob
        if a_prob is not None and b_prob is not None:
            model_side = "a" if a_prob >= b_prob else "b"
        elif a_prob is not None:
            model_side = "a"
        elif b_prob is not None:
            model_side = "b"
        opening = None
        if model_side == "a":
            opening = bout.opening.fighter_a_implied
        elif model_side == "b":
            opening = bout.opening.fighter_b_implied
        closing = None
        quotes = load_bout_quotes(
            session, bout.fighter_a.display_name, bout.fighter_b.display_name
        )
        if model_side == "a":
            closing = consensus(latest_books_for_fighter(quotes, bout.fighter_a.display_name))
        elif model_side == "b":
            closing = consensus(latest_books_for_fighter(quotes, bout.fighter_b.display_name))
        clv = None
        if opening is not None and closing is not None:
            clv = closing - opening
            clv_values.append(clv)
        grades.append(
            BoutGrade(
                bout_id=bout.bout_id,
                winner_id=winner_id,
                model_side=model_side,
                opening_implied_model_side=opening,
                closing_implied_model_side=closing,
                clv=clv,
            )
        )
    published = graded_at or datetime.now(UTC)
    as_of = published.astimezone(UTC).isoformat().replace("+00:00", "Z")
    document = ArchiveSnapshotDocument(
        snapshot_id=snapshot_id,
        published_at=card.as_of,
        event=card,
        grades=tuple(grades),
        mean_clv=_mean(clv_values),
    )
    grades_path = card_path.parent / GRADES_JSON
    payload = document.model_dump(mode="json")
    assert_public_payload(payload)
    grades_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if card_path.read_bytes() != original_bytes:
        raise ResearchPublishError("card.json mutated during grade; abort")
    upsert_index_entry(
        root,
        ArchiveIndexEntry(
            snapshot_id=snapshot_id,
            event_id=card.event_id,
            title=card.title,
            published_at=card.as_of,
            bout_count=len(card.bouts),
            graded=True,
            mean_clv=document.mean_clv,
        ),
        as_of=as_of,
    )
    if card_path.read_bytes() != original_bytes:
        raise ResearchPublishError("card.json mutated after index update")
    return document
