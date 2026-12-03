# CLI and HTTP API Reference

The CLI is authoritative; the HTTP API wraps the same application services.

## Exit codes

`0` success/PASS · `2` BLOCK · `3` REVIEW_REQUIRED · `4` invalid/non-comparable · `5` infrastructure/internal · `130` interrupted.

## CLI

```bash
eval-harness validate   --suite PATH --config PATH [--format text|json]
eval-harness run        --suite PATH --config PATH [--case ID ...] [--profile NAME] [--tag TAG] [--run-id ID] [--format text|json]
eval-harness replay     --run RUN_ID
eval-harness inspect    --run RUN_ID [--failures-only] [--format text|json]
eval-harness compare    --candidate RUN_ID --baseline CHANNEL --suite NAME [--policy PATH] [--waiver FILE ...] [--format text|json]
eval-harness promote-baseline --run RUN_ID --suite NAME --channel NAME --reason TEXT --approval-file PATH [--policy PATH]
eval-harness verify-attestation --file PATH [--commit SHA] [--run-manifest-hash H] [--baseline-hash H] [--allow-expired]
eval-harness serve      --config PATH [--policy PATH] [--suites-root DIR] [--host 127.0.0.1] [--port 8080]
eval-harness dev-token  --actor NAME --role ROLE [--role ROLE ...] [--tenant T] [--ttl-minutes N]
eval-harness --version | --help
```

`serve` and `dev-token` need `EVAL_HARNESS_JWT_SECRET` (at least 32 bytes). `dev-token` is refused when `EVAL_HARNESS_ENVIRONMENT=production`.

Environment: `EVAL_HARNESS_ENVIRONMENT`, `EVAL_HARNESS_LOG_LEVEL`, `EVAL_HARNESS_ARTIFACT_ROOT`, `EVAL_HARNESS_SECRET_REFS`, `EVAL_HARNESS_SUITES_ROOT` (directory the API may load suites from, default `./evaluation`), `EVAL_HARNESS_JWT_SECRET` (API only; never stored on the resolved config). A `./.env` file is read first; exported variables win. Secrets are referenced by environment-variable name only.

## HTTP API

Bearer token required unless noted. Errors: `{"error": {"code", "message", "retryable", "correlation_id", "details"}}`.

| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/health/live` | – | liveness |
| GET | `/health/ready` | – | artifact-store readiness |
| POST | `/v1/runs` | runner | idempotent via `Idempotency-Key`; returns `202` |
| GET | `/v1/runs/{run_id}` | reader | manifest + summary |
| GET | `/v1/runs/{run_id}/cases` | reader | `?profile=&state=` |
| POST | `/v1/comparisons` | reader | `{candidate_run_id, suite, channel}` |
| GET | `/v1/baselines/{suite}/{channel}` | reader | immutable record |
| POST | `/v1/baselines/{suite}/{channel}/promotions` | quality_owner | server-derived actor |
| GET | `/v1/samples` | quality_owner/security_admin | quarantined samples |
| POST | `/v1/samples` | runner | consent required |
| POST | `/v1/samples/{id}/review` | quality_owner | accept/reject |
| GET | `/v1/samples/{id}/draft` | quality_owner | redacted draft only |
| DELETE | `/v1/samples/{id}` | security_admin | returns deletion evidence |

Input mistakes map to stable codes: `RUN_EXISTS` (`409`, CLI exit 4), `RUN_NOT_FOUND` and `BASELINE_NOT_FOUND` (`404`, exit 4), and `DATASET_INVALID` / `CONFIG_INVALID` (`400`, exit 4), which includes a `suite_path` outside the suites root or an unsafe `run_id`.

Roles: `reader`, `runner`, `quality_owner`, `security_admin`. The server derives actor and tenant from the verified token, never from the request body.
