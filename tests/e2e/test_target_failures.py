"""A dead or misconfigured target must be loud, not a quiet 0% pass rate."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from eval_harness.cli import main
from eval_harness.errors import ExitCode
from eval_harness.reporting import format_failure, last_target_failures, summarize_failures

REPO_ROOT = Path(__file__).resolve().parents[2]
SUITE = "evaluation/datasets/golden-v1"
KEY_ENV = "TARGET_API_KEY"


@pytest.fixture
def http_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(REPO_ROOT)
    monkeypatch.setenv("EVAL_HARNESS_ARTIFACT_ROOT", str(tmp_path / "artifacts"))
    path = tmp_path / "http.json"
    path.write_text(
        json.dumps(
            {
                "target": {
                    "adapter": "http",
                    "model": "unreachable",
                    "base_url": "http://127.0.0.1:9",
                    "auth_header_env": KEY_ENV,
                    "timeout_ms": 1000,
                    "idempotent": True,
                },
                "retry": {"max_attempts": 1, "base_backoff_ms": 1, "max_backoff_ms": 1},
                "concurrency": 8,
            }
        )
    )
    return path


@pytest.mark.parametrize("value", [None, ""])
def test_missing_or_empty_auth_env_fails_fast(
    value: str | None,
    http_config: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if value is None:
        monkeypatch.delenv(KEY_ENV, raising=False)
    else:
        monkeypatch.setenv(KEY_ENV, value)
    code = main(["run", "--suite", SUITE, "--config", str(http_config), "--run-id", "ff"])
    assert code == ExitCode.INVALID
    error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert error["code"] == "CONFIG_INVALID"
    assert KEY_ENV in error["message"]
    assert not (tmp_path / "artifacts" / "runs" / "ff").exists()


def test_unreachable_target_is_surfaced_everywhere(
    http_config: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(KEY_ENV, "super-secret-value")
    code = main(["run", "--suite", SUITE, "--config", str(http_config), "--run-id", "down"])
    captured = capsys.readouterr()
    assert code == ExitCode.SUCCESS
    assert "pass_rate=0.0" in captured.out
    assert "WARNING: 50/50 case(s) got no usable answer from the target" in captured.err
    assert "transport_error: transport failure" in captured.err
    assert "super-secret-value" not in captured.err + captured.out

    assert main(["inspect", "--run", "down", "--failures-only"]) == ExitCode.SUCCESS
    inspected = capsys.readouterr().out
    assert "[target: transport_error: transport failure]" in inspected
    assert "RETRIEVAL_MISS" in inspected  # the evaluator code is still shown, now with the cause

    assert main(["inspect", "--run", "down", "--failures-only", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["cases"][0]["target_failure"]["state"] == "transport_error"

    report = (tmp_path / "artifacts" / "runs" / "down" / "report.md").read_text(encoding="utf-8")
    assert "## Target failures" in report
    assert "transport_error: transport failure" in report
    assert "| Status | completed |" in report
    assert "super-secret-value" not in report


def test_healthy_run_has_no_warning_or_failure_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(REPO_ROOT)
    monkeypatch.setenv("EVAL_HARNESS_ARTIFACT_ROOT", str(tmp_path / "artifacts"))
    args = ["run", "--suite", SUITE, "--config", "evaluation/configs/fake.json", "--run-id", "ok"]
    assert main(args) == ExitCode.SUCCESS
    assert "WARNING" not in capsys.readouterr().err
    report = (tmp_path / "artifacts" / "runs" / "ok" / "report.md").read_text(encoding="utf-8")
    assert "## Target failures" not in report


def test_only_the_final_attempt_counts_as_a_failure() -> None:
    rows = [
        {"case_id": "a", "attempt_index": 1, "state": "timeout", "error": "request timed out"},
        {"case_id": "a", "attempt_index": 2, "state": "ok", "error": None},
        {
            "case_id": "b",
            "attempt_index": 1,
            "state": "target_error",
            "error": "target returned an error status",
            "http_status": 401,
        },
    ]
    failures = last_target_failures(rows)
    assert set(failures) == {"b"}
    assert format_failure(failures["b"]) == (
        "target_error: target returned an error status (HTTP 401)"
    )
    assert summarize_failures(failures) == (
        "target_error: target returned an error status (HTTP 401) x1",
    )
