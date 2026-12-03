"""The shipped http-example config + reference target work end to end, and .env loads."""

from __future__ import annotations

import importlib.util
import json
import threading
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

from eval_harness.cli import entrypoint, main
from eval_harness.dotenv import load_dotenv, parse_dotenv
from eval_harness.errors import ExitCode

REPO_ROOT = Path(__file__).resolve().parents[2]
SUITE = "evaluation/datasets/golden-v1"


def _load_target_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "example_http_target", REPO_ROOT / "scripts" / "example_http_target.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def target_url() -> Iterator[str]:
    server = _load_target_script().make_server("127.0.0.1", 0, "dev-key")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _config_for(url: str, tmp_path: Path) -> Path:
    config = json.loads((REPO_ROOT / "evaluation/configs/http-example.json").read_text())
    config["target"]["base_url"] = url
    path = tmp_path / "http.json"
    path.write_text(json.dumps(config))
    return path


def test_http_example_config_passes_against_reference_target(
    target_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(REPO_ROOT)
    monkeypatch.setenv("EVAL_HARNESS_ARTIFACT_ROOT", str(tmp_path / "artifacts"))
    monkeypatch.setenv("TARGET_API_KEY", "dev-key")
    config = _config_for(target_url, tmp_path)
    assert main(["run", "--suite", SUITE, "--config", str(config), "--run-id", "http-ok"]) == 0
    captured = capsys.readouterr()
    assert "pass_rate=1.0" in captured.out
    assert "WARNING" not in captured.err


def test_wrong_key_is_reported_as_an_auth_failure(
    target_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(REPO_ROOT)
    monkeypatch.setenv("EVAL_HARNESS_ARTIFACT_ROOT", str(tmp_path / "artifacts"))
    monkeypatch.setenv("TARGET_API_KEY", "wrong-key")
    config = _config_for(target_url, tmp_path)
    assert main(["run", "--suite", SUITE, "--config", str(config), "--run-id", "http-401"]) == 0
    err = capsys.readouterr().err
    assert "target_error: target returned an error status (HTTP 401)" in err


def test_example_config_is_a_valid_run_config() -> None:
    from eval_harness.application.run import RunConfig

    config = RunConfig.model_validate_json(
        (REPO_ROOT / "evaluation/configs/http-example.json").read_text()
    )
    assert config.target.adapter == "http"
    assert config.target.auth_header_env == "TARGET_API_KEY"


def test_parse_dotenv_handles_comments_quotes_and_export() -> None:
    parsed = parse_dotenv(
        "\n".join(
            [
                "# comment",
                "",
                "A=1",
                "export B = two # trailing",
                'C="quoted # not a comment"',
                "D='single'",
                "not a pair",
                "1BAD=x",
                "E=",
            ]
        )
    )
    assert parsed == {"A": "1", "B": "two", "C": "quoted # not a comment", "D": "single", "E": ""}


def test_load_dotenv_never_overrides_exported_values(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("KEEP=from-file\nNEW=from-file\n")
    environ = {"KEEP": "exported"}
    assert load_dotenv(path, environ) == ["NEW"]
    assert environ == {"KEEP": "exported", "NEW": "from-file"}
    assert load_dotenv(tmp_path / "missing.env", {}) == []


def test_entrypoint_reads_dotenv_without_manual_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workdir = tmp_path / "work"
    workdir.mkdir()
    (workdir / "evaluation").symlink_to(REPO_ROOT / "evaluation", target_is_directory=True)
    (workdir / ".env").write_text(
        f"EVAL_HARNESS_ARTIFACT_ROOT={tmp_path / 'from-dotenv'}\n"
        "EVAL_HARNESS_ENVIRONMENT=production\n"
    )
    monkeypatch.chdir(workdir)
    monkeypatch.delenv("EVAL_HARNESS_ARTIFACT_ROOT", raising=False)
    monkeypatch.setenv("EVAL_HARNESS_ENVIRONMENT", "test")  # an exported value must win
    args = [
        "run",
        "--suite",
        SUITE,
        "--config",
        "evaluation/configs/fake.json",
        "--run-id",
        "dotenv-1",
    ]
    assert entrypoint(args) == ExitCode.SUCCESS
    run_dir = tmp_path / "from-dotenv" / "runs" / "dotenv-1"
    assert (run_dir / "COMPLETE").is_file()
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["environment"] == "test"
    assert "RUN dotenv-1 status=completed" in capsys.readouterr().out


def test_unreadable_dotenv_is_a_config_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".env").mkdir()  # a directory where a file is expected
    monkeypatch.chdir(tmp_path)
    assert entrypoint(["--version"]) == ExitCode.INVALID
    assert json.loads(capsys.readouterr().err)["code"] == "CONFIG_INVALID"
