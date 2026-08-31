"""Pydantic models for public_research_v1. No pick or Kelly fields."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mma_model.research.constants import (
    RESEARCH_CONTRACT_ID,
    RESEARCH_CONTRACT_VERSION,
    RESEARCH_SCHEMA_VERSION,
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FieldPresence(StrEnum):
    KNOWN = "known"
    MISSING = "missing"
    UNKNOWN = "unknown"


class OptionalString(StrictModel):
    presence: FieldPresence
    value: str | None = None

    @model_validator(mode="after")
    def _presence_matches_value(self) -> OptionalString:
        if self.presence is FieldPresence.KNOWN and (
            self.value is None or not str(self.value).strip()
        ):
            raise ValueError("known fields require a non-empty value")
        if self.presence is not FieldPresence.KNOWN and self.value is not None:
            raise ValueError("missing/unknown fields must not invent a value")
        return self


class ResearchEnvelope(StrictModel):
    schema_version: Literal[1] = RESEARCH_SCHEMA_VERSION
    contract_id: Literal["public_research"] = RESEARCH_CONTRACT_ID
    contract_version: str = RESEARCH_CONTRACT_VERSION


class RateBlock(StrictModel):
    window: Literal["career", "last_5"]
    fights_count: int = Field(ge=0)
    sig_str_landed_pm: float | None = None
    sig_str_acc: float | None = None
    td_avg_per_15: float | None = None
    sub_att_per_15: float | None = None
    ctrl_per_min: float | None = None


class Pillars(StrictModel):
    strike: float | None = None
    grapple: float | None = None
    pace: float | None = None
    momentum: float | None = None


class MethodMix(StrictModel):
    ko_tko: float | None = None
    submission: float | None = None
    decision: float | None = None


class BookQuote(StrictModel):
    bookmaker_key: str = Field(min_length=1)
    bookmaker_title: str = Field(min_length=1)
    implied_prob: Annotated[float, Field(gt=0.0, lt=1.0)]
    decimal_odds: Annotated[float, Field(gt=1.0)]
    american_odds: float
    observed_at: str = Field(min_length=1)


class OpeningLine(StrictModel):
    fighter_a_implied: float | None = None
    fighter_b_implied: float | None = None
    observed_at: str | None = None


class BoutSide(StrictModel):
    fighter_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    model_win_prob: float | None = None
    consensus_implied_prob: float | None = None
    delta: float | None = None
    method_mix: MethodMix
    pillars: Pillars
    rates_last_5: RateBlock
    books: tuple[BookQuote, ...] = ()


class BoutRow(StrictModel):
    bout_id: str = Field(min_length=1)
    weight_class: OptionalString
    published_at: str = Field(min_length=1)
    model_hash: str | None = None
    opening: OpeningLine
    fighter_a: BoutSide
    fighter_b: BoutSide


class EventCardDocument(ResearchEnvelope):
    event_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    event_date: OptionalString
    location: OptionalString
    as_of: str = Field(min_length=1)
    promotion: Literal["ufc"] = "ufc"
    fixture: bool = False
    sources: tuple[str, ...]
    bouts: tuple[BoutRow, ...]


class RecentBout(StrictModel):
    bout_id: str = Field(min_length=1)
    event_title: str = Field(min_length=1)
    event_date: OptionalString
    opponent_id: str = Field(min_length=1)
    opponent_name: str = Field(min_length=1)
    result: Literal["win", "loss", "draw", "nc", "unknown"]
    method: OptionalString


class FighterDocument(ResearchEnvelope):
    fighter_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    nickname: OptionalString
    stance: OptionalString
    reach_in: float | None = None
    height_in: float | None = None
    rates_career: RateBlock
    rates_last_5: RateBlock
    pillars: Pillars
    recent_bouts: tuple[RecentBout, ...]
    sources: tuple[str, ...]


class ArchiveIndexEntry(StrictModel):
    snapshot_id: str = Field(min_length=1)
    event_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    published_at: str = Field(min_length=1)
    bout_count: int = Field(ge=0)
    graded: bool
    mean_clv: float | None = None


class ArchiveIndexDocument(ResearchEnvelope):
    as_of: str = Field(min_length=1)
    snapshots: tuple[ArchiveIndexEntry, ...]


class BoutGrade(StrictModel):
    bout_id: str = Field(min_length=1)
    winner_id: str | None = None
    model_side: Literal["a", "b"] | None = None
    opening_implied_model_side: float | None = None
    closing_implied_model_side: float | None = None
    clv: float | None = None


class ArchiveSnapshotDocument(ResearchEnvelope):
    snapshot_id: str = Field(min_length=1)
    published_at: str = Field(min_length=1)
    event: EventCardDocument
    grades: tuple[BoutGrade, ...]
    mean_clv: float | None = None


class ManifestDocument(ResearchEnvelope):
    files: dict[str, str]


def optional_known(value: str | None) -> OptionalString:
    if value is not None and str(value).strip():
        return OptionalString(presence=FieldPresence.KNOWN, value=str(value).strip())
    return OptionalString(presence=FieldPresence.MISSING, value=None)
