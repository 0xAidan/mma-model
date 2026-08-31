"""Guard: public JSON must never carry pick / Kelly / recommendation keys."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from mma_model.research.constants import FORBIDDEN_PUBLIC_KEYS


class ForbiddenPublicFieldError(ValueError):
    """Raised when a public research payload includes a betting-recommendation field."""


def collect_forbidden_keys(payload: object, *, prefix: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            if str(key) in FORBIDDEN_PUBLIC_KEYS:
                found.append(path)
            found.extend(collect_forbidden_keys(value, prefix=path))
        return found
    if isinstance(payload, Sequence) and not isinstance(payload, (str, bytes)):
        for index, item in enumerate(payload):
            found.extend(collect_forbidden_keys(item, prefix=f"{prefix}[{index}]"))
    return found


def assert_public_payload(payload: object) -> None:
    hits = collect_forbidden_keys(payload)
    if hits:
        raise ForbiddenPublicFieldError(
            "public_research forbids pick/Kelly fields: " + ", ".join(hits)
        )
