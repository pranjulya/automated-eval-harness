"""Report projections (Markdown now, HTML/CSV later)."""

from __future__ import annotations

from .json_report import summary_payload
from .markdown import render_report
from .target_failures import (
    TargetFailure,
    format_failure,
    last_target_failures,
    load_target_failures,
    summarize_failures,
)

__all__ = [
    "TargetFailure",
    "format_failure",
    "last_target_failures",
    "load_target_failures",
    "render_report",
    "summarize_failures",
    "summary_payload",
]
