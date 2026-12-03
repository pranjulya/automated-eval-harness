"""Caller mistakes (duplicate run, unknown run/baseline, bad artifact root) are input errors."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eval_harness.api_auth import Role, issue_hs256_token
from eval_harness.cli import build_service_app, main
from eval_harness.config import AppConfig, load_config
from eval_harness.errors import ConfigError, ExitCode

REPO_ROOT = Path(__file__).resolve().parents[2]
SUITE = "evaluation/datasets/golden-v1"
FAKE = "evaluation/configs/fake.json"
POLICY = REPO_ROOT / "evaluation" / "configs" / "gate-policy-v1.json"
SECRET = "k" * 32


@pytest.fixture(autouse=True)
def _repo_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(REPO_ROOT)
    monkeypatch.setenv("EVAL_HARNESS_ARTIFACT_ROOT", str(tmp_path / "artifacts"))


def _error(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    payload: dict[str, object] = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    return payload


def test_duplicate_run_id_is_exit_four(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["run", "--suite", SUITE, "--config", FAKE, "--run-id", "dup"]
    assert main(args) == ExitCode.SUCCESS
    capsys.readouterr()
    assert main(args) == ExitCode.INVALID
    assert _error(capsys)["code"] == "RUN_EXISTS"


def test_duplicate_run_id_is_detected_before_any_target_call(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    (tmp_path / "artifacts" / "runs" / "taken").mkdir(parents=True)
    args = ["run", "--suite", SUITE, "--config", FAKE, "--run-id", "taken"]
    assert main(args) == ExitCode.INVALID
    assert _error(capsys)["code"] == "RUN_EXISTS"


@pytest.mark.parametrize("bad", ["../escape", "a/b", ".hidden", "x" * 129])
def test_unsafe_run_id_is_rejected(bad: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--suite", SUITE, "--config", FAKE, "--run-id", bad]) == ExitCode.INVALID
    assert _error(capsys)["code"] == "CONFIG_INVALID"


@pytest.mark.parametrize(
    "argv",
    [
        ["replay", "--run", "missing"],
        ["inspect", "--run", "missing"],
    ],
)
def test_unknown_run_is_exit_four(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(argv) == ExitCode.INVALID
    assert _error(capsys)["code"] == "RUN_NOT_FOUND"


def test_unknown_baseline_channel_is_exit_four(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--suite", SUITE, "--config", FAKE, "--run-id", "c1"]) == 0
    capsys.readouterr()
    code = main(["compare", "--candidate", "c1", "--baseline", "nope", "--suite", "golden-v1"])
    assert code == ExitCode.INVALID
    assert _error(capsys)["code"] == "BASELINE_NOT_FOUND"


def test_unusable_artifact_root_is_a_clear_config_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "a-file"
    blocker.write_text("not a directory")
    monkeypatch.setenv("EVAL_HARNESS_ARTIFACT_ROOT", str(blocker / "nested"))
    assert main(["run", "--suite", SUITE, "--config", FAKE]) == ExitCode.INVALID
    error = _error(capsys)
    assert error["code"] == "CONFIG_INVALID"
    assert "EVAL_HARNESS_ARTIFACT_ROOT" in str(error["message"])


def _client(tmp_path: Path) -> tuple[TestClient, dict[str, str]]:
    config = AppConfig(artifact_root=tmp_path / "api-artifacts")
    app, _adapter = build_service_app(config, REPO_ROOT / FAKE, POLICY, SECRET)
    token = issue_hs256_token(SECRET, actor="ci", roles=[Role.RUNNER, Role.READER])
    return TestClient(app), {"Authorization": f"Bearer {token}"}


def test_api_maps_not_found_and_conflict(tmp_path: Path) -> None:
    client, headers = _client(tmp_path)
    body = {"suite_path": SUITE, "run_id": "api-dup"}
    assert client.post("/v1/runs", headers=headers, json=body).status_code == 202

    duplicate = client.post("/v1/runs", headers=headers, json=body)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "RUN_EXISTS"

    unknown = client.get("/v1/runs/missing", headers=headers)
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "RUN_NOT_FOUND"

    baseline = client.get("/v1/baselines/golden-v1/nope", headers=headers)
    assert baseline.status_code == 404
    assert baseline.json()["error"]["code"] == "BASELINE_NOT_FOUND"

    traversal = client.post(
        "/v1/runs", headers=headers, json={"suite_path": SUITE, "run_id": "../../evil"}
    )
    assert traversal.status_code == 400


@pytest.mark.parametrize(
    "bad",
    ["/etc", "../..", "evaluation/../src", "/", "", "evaluation/datasets/golden-v1/\x00", "~"],
)
def test_api_rejects_suite_paths_outside_the_suites_root(bad: str, tmp_path: Path) -> None:
    client, headers = _client(tmp_path)
    response = client.post("/v1/runs", headers=headers, json={"suite_path": bad})
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "DATASET_INVALID"
    assert not any((tmp_path / "api-artifacts" / "runs").iterdir())


def test_api_rejects_symlink_escaping_the_suites_root(tmp_path: Path) -> None:
    outside = tmp_path / "outside-suite"
    outside.mkdir()
    link = tmp_path / "link"
    link.symlink_to(outside, target_is_directory=True)
    config = AppConfig(artifact_root=tmp_path / "a", suites_root=tmp_path / "allowed")
    (tmp_path / "allowed").mkdir()
    (tmp_path / "allowed" / "escape").symlink_to(outside, target_is_directory=True)
    app, _adapter = build_service_app(config, REPO_ROOT / FAKE, POLICY, SECRET)
    token = issue_hs256_token(SECRET, actor="ci", roles=[Role.RUNNER])
    response = TestClient(app).post(
        "/v1/runs",
        headers={"Authorization": f"Bearer {token}"},
        json={"suite_path": str(tmp_path / "allowed" / "escape")},
    )
    assert response.status_code == 400


def test_api_accepts_in_root_absolute_and_relative_paths(tmp_path: Path) -> None:
    client, headers = _client(tmp_path)
    relative = client.post("/v1/runs", headers=headers, json={"suite_path": SUITE, "run_id": "r1"})
    absolute = client.post(
        "/v1/runs",
        headers=headers,
        json={"suite_path": str(REPO_ROOT / SUITE), "run_id": "r2"},
    )
    assert relative.status_code == 202
    assert absolute.status_code == 202


def test_suites_root_is_configurable_via_env(tmp_path: Path) -> None:
    assert load_config({}).suites_root == Path("evaluation")
    assert load_config({"EVAL_HARNESS_SUITES_ROOT": "my-suites"}).suites_root == Path("my-suites")
    with pytest.raises(ConfigError, match="suites root"):
        load_config({"EVAL_HARNESS_SUITES_ROOT": " "})
