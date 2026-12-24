# Rulesmith

[![CI](https://github.com/ionut-banu/rulesmith/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ionut-banu/rulesmith/actions/workflows/ci.yml?query=branch%3Amain)

A web app for checking whether a data file is fit to use, without writing a
throwaway script every time a new export lands.

## The problem

Teams that receive recurring data files (a daily orders export, a weekly
partner feed) keep asking the same question: *is today's file good?* The usual
answer is an ad-hoc pandas script or a manual eyeball in a spreadsheet. The
checks live in someone's head or a notebook, they are not repeatable, and
nobody can see whether quality is getting better or worse over time.

Rulesmith turns those checks into named, reusable rules attached to a dataset.
Every new upload is checked against the rules automatically, and the results
are kept as a history.

## What it does

- **Datasets** — create a named dataset (e.g. "daily orders export"). A
  dataset owns rules and collects uploads over time.
- **Rules** — write each rule as a short row-level expression, for example
  `amount > 0`, `quantity >= 1 and quantity <= 100` or
  `status == 'paid' or status == 'shipped'`. A row passes when the expression
  is true.
  Rules can be added, edited and deleted at any time.
- **Uploads** — upload a CSV, JSON or Parquet file (up to 20 MB) to a dataset.
  Uploading creates a **run** that evaluates every rule against every row.
- **Results** — for each run, every rule shows a verdict (`pass`, `fail` or
  `broken`) with pass and fail counts. You can expand a rule to see the failing
  rows and download the run as a CSV report.
- **History** — the dataset page lists past runs and shows a pass-rate trend
  (share of rows that passed, across runs).

## Expected behaviour

- A rule that references a column missing from the uploaded file is marked
  **broken** for that run and skipped. The other rules still run. A run with a
  broken rule is never reported as a clean pass.
- Editing a rule never changes past runs. Runs are a historical record.
- The same file and the same rule always produce the same verdict.
- A row on which a rule's expression raises an error (for example text
  compared with a number, or division by zero) counts as a failing row for
  that rule, and the upload still completes. One non-numeric cell in a CSV
  column can make the whole column text, so every row then fails a numeric
  comparison such as `amount > 0`.
- Expressions are evaluated with
  [simpleeval](https://github.com/danthedeckie/simpleeval). User input never
  reaches Python's `eval` or `exec`.
- Invalid uploads (wrong extension, malformed file, over 20 MB) are rejected
  with a visible error on the dataset page, and no run is created.
- There is no login. Rulesmith is a single shared workspace (a deliberate v1
  simplification; see `_docs/plan.md`).

## Try it

[`sample-data/README.md`](sample-data/README.md) is a five-minute walkthrough
with small synthetic files and exact expected results. Run it locally (see
*Running locally*) or with Docker (`make up`).

There is no public demo at the moment: Rulesmith has no login, so the
deployed apps are kept offline (see *Deployment*).

A run with passing, failing and broken rules:

![A Rulesmith run page showing two passing rules, one failing rule and one broken rule](_docs/img/run.png)

The dataset page, with its upload form, rules and pass-rate trend:

![A Rulesmith dataset page showing the upload form, four rules and the row pass rate trend](_docs/img/dataset.png)

## Architecture

- **Backend:** Python, FastAPI, SQLAlchemy
- **Frontend:** server-rendered Jinja2 templates with HTMX for partial updates
  (for example, expanding failing rows in place)
- **Database:** SQLite for local development and tests, Postgres for
  containers and deployed environments
- **Data processing:** pandas and pyarrow (CSV, JSON, Parquet)

Details: [`_docs/architecture.md`](_docs/architecture.md).

## Running locally

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run uvicorn rulesmith.app:app --reload
```

Open http://localhost:8000/datasets.

Configuration (environment variables; unset or empty uses the default):

| Variable | Default | Meaning |
|---|---|---|
| `RULESMITH_DATABASE_URL` | `sqlite:///./data/rulesmith.db` | SQLAlchemy URL, e.g. `postgresql+psycopg://user:pass@host:5432/rulesmith` |
| `RULESMITH_UPLOAD_DIR` | `./data/uploads` | Where uploads are stored, as `<dir>/<dataset id>/` |

Tables are created on start. Paths are relative to the working directory, and
`./data` is created if missing and git-ignored.

## Running with Docker

Requires Docker with Compose v2. `make up` starts the app and Postgres 16.

```bash
make up     # build and start in the background (safe to run twice)
make logs   # tail the app logs
make down   # stop and remove containers, keep data
```

Open http://localhost:8000/datasets. Postgres is not published on a host port.

The app runs as the non-root user `app` (uid 10001). The image's entrypoint
(`deploy/entrypoint.sh`) starts as root only to create `RULESMITH_UPLOAD_DIR`
and hand it to `app`, so a root-owned volume (as on Fly) is writable.

Data lives in two named volumes, `rulesmith_pgdata` (Postgres) and
`rulesmith_uploads` (uploaded files). They survive `make down`. To reset
all data, run `docker compose down -v`.

The compose file sets `RULESMITH_DATABASE_URL` and `RULESMITH_UPLOAD_DIR`
(see *Running locally*). The Postgres credentials are local-only,
dev-only placeholders defined in `docker-compose.yaml`; they are not used
in deployed environments.

Manual check that data survives a restart:

1. `make up`
2. Open http://localhost:8000/datasets and create a dataset.
3. Add a rule `age >= 30` to it.
4. Upload `tests/fixtures/loader/valid.csv` (3 rows). The run shows the rule
   failing for Bob's row.
5. `make down && make up`
6. `/datasets` still lists the dataset, the rule is still on its page, the run
   is still in its history, and the run's failing-rows view still shows Bob's
   row (the uploaded file survived, not only the database).

## Observability

Telemetry (traces, metrics, JSON logs over OTLP) is off unless
`OTEL_EXPORTER_OTLP_ENDPOINT` is set. Logs are always JSON on stdout.

```bash
make obs-up   # Grafana + Tempo + Loki + Prometheus at http://localhost:3000 (admin / admin)
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318 uv run uvicorn rulesmith.app:app
# or, for the Docker stack:
OTEL_EXPORTER_OTLP_ENDPOINT=http://host.docker.internal:4318 make up
make obs-down

# trip the RulesmithChecksFailing alert (app started with RULESMITH_FAIL_UPLOADS=1)
make simulate-failures
```

`RULESMITH_ENV` (default `local`) and `RULESMITH_VERSION` (default `dev`) label
the telemetry, and `GET /health` reports the version
(`{"status": "ok", "version": "dev"}`). The "Rulesmith — checks" dashboard is provisioned
automatically, as is the `RulesmithChecksFailing` alert rule (test-only switch
`RULESMITH_FAIL_UPLOADS`, never for prod). Details and the manual check: [`_docs/observability.md`](_docs/observability.md).

## Deployment

**Currently offline.** Both apps were scaled to zero on 2026-12-23 because
Rulesmith has no login or rate limiting, so anyone could upload files to them.
The `Deploy dev` workflow is disabled, so pushes to `main` do not redeploy.
The setup below is what ran in production and can be brought back: see
[*Taking the apps offline and back*](_docs/deployment.md#taking-the-apps-offline-and-back).

Two environments on Fly.io in Frankfurt, `rulesmith-dev` and
`rulesmith-prod`, both running the same image. Each app runs one machine with
its own upload volume and its own Neon Postgres database. The image is built
once for dev and prod deploys that same image. Setup, deploy commands and checks: [`_docs/deployment.md`](_docs/deployment.md).

When `Deploy dev` is enabled, every push to `main` that passes CI is built
once and deployed to dev automatically by that workflow, which fails unless
dev then reports the new tag on `/health`. Prod is promoted by hand: a human runs
`Promote prod` with a tag, and running it with an older tag is the rollback.
See [*Continuous deployment*](_docs/deployment.md#continuous-deployment).

## On-call agent

`make on-call` polls Grafana (`make obs-up` stack) and starts a headless
`claude -p` session in the on-call role for each new `RulesmithChecksFailing`
alert; the agent works on its own `on-call/...` branch and cannot push or
deploy. Try it without side effects: `make on-call ARGS="--once --dry-run"`.
Prerequisites, permission model and the end-to-end drill: [`on-call-engineer/README.md`](on-call-engineer/README.md).
A real drill run (alert → agent → tested fix on a branch → incident issue #29) is in
[`on-call-engineer/examples/2026-11-07-drill/`](on-call-engineer/examples/2026-11-07-drill/).

## Tests

| Command | What it does | Needs |
|---|---|---|
| `make test` | Unit tests only (`uv run pytest`) | Nothing else; no Docker |
| `make test-integration` | Builds and starts the Docker stack, waits for `/health`, runs `tests/integration` over HTTP, then tears the stack down (also on failure; prints the app logs if it never turns healthy) | Docker with Compose v2, port 8000 free |
| `make test-all` | `make test`, then `make test-integration`; fails if either fails | Same as the two above |

Plain `uv run pytest` collects only the unit tests. The integration tests run
only when named: `uv run pytest tests/integration` (stack must already be
up).

`make test-integration` uses its own Compose project, `rulesmith-it`, so its
containers and volumes (`rulesmith-it_pgdata`, `rulesmith-it_uploads`) are
separate from your dev stack's `rulesmith_pgdata` / `rulesmith_uploads`,
which it never touches. Its volumes are deleted at teardown. If port 8000 is
already in use the target fails immediately instead of testing the wrong
server.

The integration tests talk to `RULESMITH_BASE_URL` (default
`http://localhost:8000`). If nothing answers there, the suite stops with one
message naming the URL. Every dataset they create has a random name, so they
can be re-run against a non-empty database. The restart scenario runs
`docker compose restart app` in the repo root.

### CI

GitHub Actions (`.github/workflows/ci.yml`, workflow `CI`) runs on every pull
request and on every push to `main`, with no secrets. It has two independent
jobs that run in parallel:

| Job (check name) | Command |
|---|---|
| `unit` | `uv sync`, then `uv run pytest` (same as `make test`) |
| `integration` | `uv sync`, then `make test-integration` |

The same commands run locally: `make test` and `make test-integration`. The
check names `unit` and `integration` are stable so a repo admin can register
them as required checks (branch protection on `main`; not set up yet, so CI
reports failures but does not block merging). New pushes to a PR cancel its
stale run; runs on `main` are never cancelled.

CI still uses no secrets, and `ci.yml` does not deploy. On `main`, the
separate `Deploy dev` workflow (`.github/workflows/deploy-dev.yml`) follows a
CI run that passed and deploys that commit to dev; `Promote prod`
(`.github/workflows/promote-prod.yml`) is run by hand. Both are described in
[`_docs/deployment.md`](_docs/deployment.md#continuous-deployment).

## How this was built

Rulesmith was built spec-first with a team of coding agents.

- **Specification:** [`_docs/plan.md`](_docs/plan.md) — the product spec,
  written before any code.
- **Task tracker:** [GitHub issues](https://github.com/ionut-banu/rulesmith/issues?q=is%3Aissue).
  Every issue is groomed into goal, acceptance criteria, out of scope and
  constraints before implementation. Agent activity is visible in the issue
  comments (grooming, implementation notes, `QA: PASS` / `QA: FAIL` verdicts).
- **Agent team:** product manager, software engineer, QA engineer and on-call
  engineer, defined in [`_docs/team/`](_docs/team/). The workflow between them
  (groom → implement → verify, loop on FAIL) is in
  [`_docs/process.md`](_docs/process.md).
- **Context:** [`AGENTS.md`](AGENTS.md) is the entry point for every agent
  session and links to the modular docs in `_docs/`.

## Final project criteria map

| Criterion | Where to find it |
|---|---|
| Problem description | This README |
| Product specification | `_docs/plan.md` + GitHub issues with acceptance criteria and agent comments |
| Agent team | `_docs/team/`, `_docs/process.md`, `.claude/agents/` |
| Context management | `AGENTS.md` → `_docs/` |
| Application | FastAPI + Jinja2/HTMX + SQLite (dev/tests) or Postgres (`RULESMITH_DATABASE_URL`); see *Running locally*; sample files and walkthrough in `sample-data/` (see *Try it*) |
| Testing | `tests/` (unit, including `tests/test_sample_data.py`, which keeps the `sample-data/` walkthrough true), `tests/integration/` (integration against Docker Compose); `make test`, `make test-integration`, `make test-all` |
| Containerization | `Dockerfile`, `docker-compose.yaml`, `Makefile`; see *Running with Docker* |
| Deployment | `deploy/fly.dev.toml`, `deploy/fly.prod.toml`, `_docs/deployment.md` (Fly.io dev + prod, Neon Postgres); see *Deployment* |
| CI/CD | CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml), unit + integration on PR and push to `main`) → CD to dev ([`.github/workflows/deploy-dev.yml`](.github/workflows/deploy-dev.yml), after CI passes on `main`) → manual prod ([`.github/workflows/promote-prod.yml`](.github/workflows/promote-prod.yml), promotion and rollback by tag); see `_docs/deployment.md` [*Continuous deployment*](_docs/deployment.md#continuous-deployment) |
| Observability | `src/rulesmith/telemetry.py`, `observability/`, `_docs/observability.md`; see *Observability* |
| Alerting | `observability/grafana/alerting/rulesmith-alerts.yaml`, failure switch `RULESMITH_FAIL_UPLOADS` + `make simulate-failures` (`scripts/simulate_failures.py`), `_docs/observability.md` *Alerting* |
| On-call agent | `on-call-engineer/` (`poller.py`, its `README.md`), `make on-call`, role in `_docs/team/on-call-engineer.md`; real drill run in `on-call-engineer/examples/2026-11-07-drill/` (incident #29); see *On-call agent* |

## License

[MIT](LICENSE)
