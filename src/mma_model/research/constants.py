"""public_research_v1 contract constants."""

from __future__ import annotations

from typing import Final

RESEARCH_SCHEMA_VERSION: Final[int] = 1
RESEARCH_CONTRACT_ID: Final[str] = "public_research"
RESEARCH_CONTRACT_VERSION: Final[str] = "1.0.0"

UPCOMING_CARD_JSON: Final[str] = "upcoming-card.json"
ARCHIVE_INDEX_JSON: Final[str] = "archive-index.json"
MANIFEST_JSON: Final[str] = "manifest.json"
FIGHTERS_DIR: Final[str] = "fighters"
SNAPSHOTS_DIR: Final[str] = "snapshots"
CARD_JSON: Final[str] = "card.json"
GRADES_JSON: Final[str] = "grades.json"

FORBIDDEN_PUBLIC_KEYS: Final[frozenset[str]] = frozenset(
    {
        "confirmed_value",
        "price_target",
        "no_bet",
        "kelly",
        "actionable_decimal",
        "actionable_american",
        "actionable_or_better",
        "strong_value_decimal",
        "strong_value_american",
        "strong_value_or_better",
        "exact_ev",
        "primary_state",
        "recommendation",
        "confirmed_value_ranked",
        "price_target_watchlist",
        "no_bet_ids",
    }
)

PUBLIC_SOURCES: Final[tuple[str, ...]] = (
    "Derived rates from UFC Stats–shaped fight logs (attributed, not copied tables)",
    "Implied probabilities from The Odds API–shaped snapshots when matched",
    "Model probabilities from mma-model predictions when a matching row exists",
)
