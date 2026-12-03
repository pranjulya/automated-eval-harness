"""Surface target-side failures (auth, transport, timeouts) that scores alone would hide.

When the target never produced a usable answer, evaluators report misleading findings such as
``RETRIEVAL_MISS``. The real cause is recorded per attempt; this module summarises it for the
CLI warning, ``inspect`` and ``report.md``.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "TargetFailure",
    "format_failure",
    "last_target_failures",
    "load_target_failures",
    "summarize_failures",
]

_OK_STATE = "ok"


@dataclass(frozen=True, slots=True)
class TargetFailure:
    case_id: str
    state: str
    error: str | None
    http_status: int | None


def format_failure(failure: TargetFailure) -> str:
    """Single-line, secret-free description, e.g. ``target_error: ... (HTTP 401)``."""

    detail = failure.error or "no detail recorded"
    suffix = f" (HTTP {failure.http_status})" if failure.http_status is not None else ""
    return f"{failure.state}: {detail}{suffix}"


def last_target_failures(rows: Iterable[Mapping[str, object]]) -> dict[str, TargetFailure]:
    """Return the final failed attempt per case; cases whose last attempt succeeded are absent."""

    latest: dict[str, tuple[int, Mapping[str, object]]] = {}
    for row in rows:
        case_id = str(row["case_id"])
        index = int(str(row.get("attempt_index", 0)))
        if case_id not in latest or index >= latest[case_id][0]:
            latest[case_id] = (index, row)
    failures: dict[str, TargetFailure] = {}
    for case_id, (_, row) in latest.items():
        state = str(row.get("state", _OK_STATE))
        if state == _OK_STATE:
            continue
        error = row.get("error")
        status = row.get("http_status")
        failures[case_id] = TargetFailure(
            case_id=case_id,
            state=state,
            error=str(error) if error is not None else None,
            http_status=int(str(status)) if status is not None else None,
        )
    return failures


def load_target_failures(bundle: Path) -> dict[str, TargetFailure]:
    attempts = bundle / "attempts.jsonl"
    if not attempts.is_file():
        return {}
    rows = [
        json.loads(line)
        for line in attempts.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return last_target_failures(rows)


def summarize_failures(failures: Mapping[str, TargetFailure]) -> tuple[str, ...]:
    """Most common failure descriptions with counts, most frequent first."""

    counts = Counter(format_failure(failure) for failure in failures.values())
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return tuple(f"{description} x{count}" for description, count in ordered)
