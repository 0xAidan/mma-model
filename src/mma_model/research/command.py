"""CLI helpers for `mma-model research`."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from mma_model.config import get_settings
from mma_model.db.session import _attach_sqlite_listeners
from mma_model.quality.constants import EXIT_INTERNAL, EXIT_OK
from mma_model.research.builder import ResearchBuildError
from mma_model.research.forbidden import ForbiddenPublicFieldError
from mma_model.research.grades import grade_snapshot
from mma_model.research.publisher import ResearchPublishError, publish_research


def run_research_command(args: object) -> int:
    research_cmd = getattr(args, "research_cmd", None)
    db_url = getattr(args, "database_url", None) or get_settings().mma_database_url
    if not db_url:
        print("research configuration error: empty database url")
        return EXIT_INTERNAL
    output = Path(getattr(args, "output"))
    engine = create_engine(str(db_url), future=True)
    _attach_sqlite_listeners(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    try:
        with session_factory() as session:
            if research_cmd == "publish":
                card = publish_research(
                    session,
                    output_root=output,
                    event_id=getattr(args, "event_id", None),
                    snapshot_id=getattr(args, "snapshot_id", None),
                )
                print(
                    f"research publish ok event_id={card.event_id} "
                    f"bouts={len(card.bouts)} root={output}"
                )
                return EXIT_OK
            if research_cmd == "grade":
                snapshot_id = getattr(args, "snapshot_id", None)
                if not snapshot_id:
                    print("research configuration error: --snapshot-id is required")
                    return EXIT_INTERNAL
                document = grade_snapshot(
                    session,
                    output_root=output,
                    snapshot_id=str(snapshot_id),
                    graded_at=datetime.now(UTC),
                )
                print(
                    f"research grade ok snapshot_id={document.snapshot_id} "
                    f"mean_clv={document.mean_clv} root={output}"
                )
                return EXIT_OK
            print(f"research configuration error: unknown command {research_cmd!r}")
            return EXIT_INTERNAL
    except (ResearchBuildError, ResearchPublishError, ForbiddenPublicFieldError) as exc:
        print(f"research failed: {exc}")
        return EXIT_INTERNAL
    finally:
        engine.dispose()
