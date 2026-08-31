"""Write public_research JSON trees. Snapshots are append-only."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from mma_model.research.builder import (
    build_event_card,
    fighters_for_card,
    select_event,
)
from mma_model.research.constants import (
    ARCHIVE_INDEX_JSON,
    CARD_JSON,
    FIGHTERS_DIR,
    MANIFEST_JSON,
    SNAPSHOTS_DIR,
    UPCOMING_CARD_JSON,
)
from mma_model.research.forbidden import assert_public_payload
from mma_model.research.schema import (
    ArchiveIndexDocument,
    ArchiveIndexEntry,
    EventCardDocument,
    ManifestDocument,
)


class ResearchPublishError(ValueError):
    """Filesystem or snapshot-immutability failure."""


def _dump(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    parsed = json.loads(text)
    assert_public_payload(parsed)
    path.write_text(text, encoding="utf-8")


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _load_index(output_root: Path) -> ArchiveIndexDocument:
    path = output_root / ARCHIVE_INDEX_JSON
    if not path.exists():
        return ArchiveIndexDocument(as_of=_iso(datetime.now(UTC)), snapshots=())
    return ArchiveIndexDocument.model_validate_json(path.read_text(encoding="utf-8"))


def write_archive_index(output_root: Path, document: ArchiveIndexDocument) -> None:
    _dump(output_root / ARCHIVE_INDEX_JSON, document.model_dump(mode="json"))


def upsert_index_entry(output_root: Path, entry: ArchiveIndexEntry, *, as_of: str) -> None:
    current = _load_index(output_root)
    kept = [row for row in current.snapshots if row.snapshot_id != entry.snapshot_id]
    kept.append(entry)
    kept.sort(key=lambda row: row.published_at, reverse=True)
    write_archive_index(
        output_root,
        ArchiveIndexDocument(as_of=as_of, snapshots=tuple(kept)),
    )


def snapshot_card_path(output_root: Path, snapshot_id: str) -> Path:
    return output_root / SNAPSHOTS_DIR / snapshot_id / CARD_JSON


def publish_research(
    session: Session,
    *,
    output_root: Path | str,
    event_id: str | None = None,
    snapshot_id: str | None = None,
    published_at: datetime | None = None,
) -> EventCardDocument:
    root = Path(output_root)
    published = published_at or datetime.now(UTC)
    event = select_event(session, event_id)
    card = build_event_card(session, event=event, published_at=published)
    snap_id = snapshot_id or f"snap-{event.id}-{published.strftime('%Y%m%dT%H%M%SZ')}"
    card_path = snapshot_card_path(root, snap_id)
    if card_path.exists():
        raise ResearchPublishError(
            f"snapshot {snap_id} already exists; card.json is immutable"
        )
    payload = card.model_dump(mode="json")
    _dump(root / UPCOMING_CARD_JSON, payload)
    _dump(card_path, payload)
    for fighter in fighters_for_card(session, card):
        _dump(
            root / FIGHTERS_DIR / f"{fighter.fighter_id}.json",
            fighter.model_dump(mode="json"),
        )
    upsert_index_entry(
        root,
        ArchiveIndexEntry(
            snapshot_id=snap_id,
            event_id=card.event_id,
            title=card.title,
            published_at=card.as_of,
            bout_count=len(card.bouts),
            graded=False,
            mean_clv=None,
        ),
        as_of=card.as_of,
    )
    _dump(
        root / MANIFEST_JSON,
        ManifestDocument(
            files={
                UPCOMING_CARD_JSON: "Current upcoming card",
                ARCHIVE_INDEX_JSON: "Snapshot index",
                f"{SNAPSHOTS_DIR}/{snap_id}/{CARD_JSON}": "Frozen card",
            }
        ).model_dump(mode="json"),
    )
    return card


def load_frozen_card(output_root: Path, snapshot_id: str) -> EventCardDocument:
    path = snapshot_card_path(output_root, snapshot_id)
    if not path.exists():
        raise ResearchPublishError(f"missing frozen card for snapshot {snapshot_id}")
    return EventCardDocument.model_validate_json(path.read_text(encoding="utf-8"))
