# Adaptive Training Coach (running)

A local-first factual training log for one runner. It preserves detailed completed runs, syncs Garmin activity, per-lap FIT data and wellness data, and exports a fixed-format daily Markdown handoff (Today's Training → Export for ChatGPT) for an external AI to review and plan from.

The application is deliberately not an autonomous coach. It does not turn duration and RPE into load, fatigue, readiness, or recovery scores. A Web AI can analyse the exported daily handoff; plans live with that AI, not in this app.

This README describes the checked-in runtime. [Product specification](docs/product-spec.md) is the normative V1 acceptance contract; where it is more ambitious than the implementation, the implementation-status notes in [AI contracts](docs/ai-contracts.md), [data model](docs/data-model.md), and [training engine](docs/training-engine.md) take precedence as a statement of current behavior.

## What it covers

- Running only. Older climbing rows stay in the database but are no longer shown, logged or exported
- Today's Training as the home view; a Calendar with an Apple-style week time grid or month grid of runs, a period overview against the previous period, a Strava-style rolling trend (7 days / 30 days / 3 months / 12 months; distance, time, elevation, runs) and recovery trends; and a filterable run log with per-run Garmin FIT sync and ChatGPT export
- Garmin running evidence, sleep, resting HR, HRV, stress and Body Battery stored locally with source revisions and sync history
- Manual entry for a run the watch did not record
- Strict running types (`EASY`, `LONG_RUN`, `QUALITY`, `RACE`, `UNCLASSIFIED` for unclassified imports)
- Screenshot, natural-language, and voice-assisted workout entry with preview-before-save
- Garmin MCP sync with native-ID deduplication, existing-workout reconciliation and optional RPE/feedback review
- Data Sources view with factual daily readings, date-range backfill and partial/failure visibility
- Fixed `TRAINING_WEEKLY_REPORT_V1` and `TRAINING_MONTHLY_REPORT_V1` Markdown exports
- Deterministic `TRAINING_WEEKLY_PLAN_V1` and `TRAINING_MONTHLY_PLAN_V1` preview/import, with a structured readable monthly-block view
- Versioned JSON backup/restore, CSV export, and removable demo data

Strength, CrossFit/conditioning, and mobility remain supporting factual records. They do not have a separate goal or analytical score.

## Architecture

The browser client is React, strict TypeScript, and Vite. The local API is FastAPI with Pydantic schemas, a layered service and deterministic training engine, SQLAlchemy persistence, Alembic migrations, and SQLite. OpenAI integrations are optional backend adapters.

```text
frontend/                         backend/
  React pages and components       app/api.py           HTTP boundary
  typed API client                 app/services/        use cases
  views and formatting             app/services/        reports and plan parser
                                    app/ai/              optional provider calls
                                    app/models.py, db.py relational persistence

backend/data/training_coach.db    local data (not committed)
```

See [ARCHITECTURE.md](ARCHITECTURE.md) and the contracts in [docs/](docs/).

## Requirements

- Python 3.11 or newer
- Node.js 20.19+ (or 22.12+) and pnpm 11
- GNU Make
- SQLite support in Python
- Optional: an OpenAI API key for image, language and transcription workflows
- Optional: GitHub CLI (`gh`) for repository creation and push

## Install and run

From the repository root:

```bash
cp .env.example .env
make install
make dev
```

`make dev` applies local migrations, starts FastAPI at `http://127.0.0.1:8000`, and starts Vite at `http://127.0.0.1:5173`. Stop both with `Ctrl-C`. Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

The SQLite database is stored at:

```text
backend/data/training_coach.db
```

`make migrate` safely adopts the recognised unversioned SQLite schema produced by early
`create_all` builds. It writes and verifies a timestamped `*.pre-alembic-*.bak` beside the
database before changing schema or stamping a revision. Unknown schema drift, or legacy RPE
values that cannot be preserved under the current constraints, stop the migration without a
stamp.

Useful commands:

```bash
make migrate       # apply Alembic migrations
make dev           # run backend and frontend together
make remote-server # build one-origin HTML and serve it on Mac for a private tunnel
make app-start     # build and start in the background, independent of the terminal/chat
make app-status    # check whether the local app is available
make test          # full verification suite
make backend-test  # pytest only
make frontend-test # Vitest only
make build         # production frontend build
make lint          # backend and frontend lint
make clean         # remove generated caches/build output, not athlete data
```

## Start automatically at login (macOS)

```bash
bash scripts/macos/install-autostart.sh    # enable the staged app at login and start it now
bash scripts/macos/restart-app.sh          # after an update: stop, migrate, start again
bash scripts/macos/uninstall-autostart.sh  # stop starting at login
```

The installer registers a per-user launchd service that starts after login, runs the database
migrations and serves the app at `http://127.0.0.1:8000`. macOS relaunches the service
when it exits. The service uses the staged runtime under
`~/Library/Application Support/Adaptive Training Coach/current`. The database, FIT files,
media and background log live in the adjacent `data` directory. Keep the project’s
`DATABASE_URL`, `GARMIN_FIT_DIR` and `MEDIA_DIR` pointed there. After changing code or
configuration, run `make build` and then `bash scripts/macos/restart-app.sh` to refresh
the installed copy. The health endpoint checks database access before reporting success.

## Environment configuration

`.env.example` documents the supported day-to-day local settings. `.env` is ignored by Git.

| Variable | Purpose | Default behaviour |
| --- | --- | --- |
| `DATABASE_URL` | SQLAlchemy SQLite URL | Resolves to `backend/data/training_coach.db` |
| `VITE_API_BASE_URL` | Vite development API base | `http://127.0.0.1:8000/api/v1`; production builds always use same-origin `/api/v1` for phone access |
| `CORS_ORIGINS` | JSON array of allowed browser origins | Vite localhost origins |
| `OPENAI_API_KEY` | Optional provider credential | AI features report unavailable when blank |
| `OPENAI_MODEL` | Text analysis/coaching model | Chosen in backend configuration |
| `OPENAI_VISION_MODEL` | Screenshot extraction model | Chosen in backend configuration |
| `OPENAI_TRANSCRIBE_MODEL` | Voice transcription model | Chosen in backend configuration |
| `GARMIN_MCP_COMMAND` | Local authenticated MCP executable | `uvx` |
| `GARMIN_MCP_ARGS` | JSON argument list | `["--offline","garmin-personal-mcp"]`; uses the existing cached installation |
| `GARMIN_SYNC_DEFAULT_DAYS` | Recent date range refreshed | 28 days |
| `GARMIN_DETAIL_LIMIT` | Activity details fetched per sync | 12, repeat to continue |
| `RETAIN_RAW_SCREENSHOTS` | Retain uploaded screenshots locally | `false` |
| `RETAIN_RAW_AUDIO` | Retain uploaded voice-note audio locally | `false` |
| `LOAD_DEMO_DATA` | Explicitly enable demo-data loading | `false` |

Do not put API keys in frontend variables, source files, screenshots, commits, or backups. Core training features do not require a key.

## Private phone access

For this Mac's `https://training.zjin.dev` deployment, see
[Mac hosting with Cloudflare](docs/mac-hosting.md), including startup, backups and troubleshooting.

Use `make app-start` for an everyday background instance. It starts the built application in
an independent process session with file-backed logs at `backend/data/app-background.log`,
checks readiness before reporting success, and reuses an already healthy server. Closing the
invoking terminal or finishing a coding chat does not stop it. After restarting or logging out
of the Mac, run `make app-start` again. `make dev` and `make remote-server` remain foreground
development commands.

For automatic startup after login on a staged Mac, use the installer above. The service
works from Application Support and writes `data/app-background.log` there.

`make remote-server` builds the React application with a same-origin `/api/v1` base and serves
the HTML, assets, SPA routes, and API from FastAPI on `127.0.0.1:8000`. A private HTTPS tunnel
such as Tailscale Serve can proxy that single loopback service without exposing SQLite or a
development server directly to the LAN or public internet.

Install Tailscale on the Mac and phone, sign in to the same private tailnet, then configure the
Mac after adding its exact `https://<device>.<tailnet>.ts.net` URL to `CORS_ORIGINS`:

```bash
make remote-server
tailscale serve http://127.0.0.1:8000
```

Open the HTTPS URL printed by Tailscale on the phone. All reads and writes still use the SQLite
database on the Mac. The Mac must remain awake, connected to Tailscale, and running the server.
Use Tailscale **Serve**, not Funnel: Serve is private to the tailnet, while Funnel is public.

## Data and optional AI-assisted entry

All provider calls run on the backend. OpenAI is used only for optional screenshot/text extraction, transcription in the normal UI. The daily handoff export is deterministic and works without an API key.

Workout import always follows:

```text
Extract -> structured preview -> athlete correction -> confirmation -> save
```

Unknown extraction values remain `null`; extracted workout fields retain confidence and source metadata. Screenshot and raw-audio retention is off by default. A failed file request may leave a `media_imports` audit row, but it does not create a completed workout and cannot edit the plan.

Workout voice input and running feedback use the browser MediaRecorder. Transcripts remain editable and require confirmation before saving.

Garmin sync connects directly to the locally authenticated Garmin Personal MCP server. Install/authenticate that server once using its own setup; this app reuses that configuration and does not route data through Strava. A launchable command is not proof of authentication: the first sync verifies actual connectivity and records any failure. Credentials remain backend-only. The default offline uvx launch requires the package to already be cached.

Use **Data Sources → Sync Garmin** or **Workout Log → Sync Garmin**. Objective running measurements are saved immediately, with missing run type and RPE left unknown. The Inbox supplements those records.

For a longer initial backfill, run from `backend/`:

```bash
.venv/bin/python -m app.garmin_sync --start 2026-02-09 --end 2026-11-15
```

The CLI splits long ranges, reports counts only, and exits 0 on success, 2 on partial coverage, 1 on failure. Sync is manual in this release. Per-lap data is parsed from each run's original FIT file, downloaded through the Garmin MCP into `backend/data/garmin_fit/`. See [the data-layer comparison and contract](docs/data-layer.md) for supported fields, missing-data rules and remaining gaps.

Training Notes and Progress have been removed, including their dedicated tables and API. Historical completed workouts and plans remain. Back up before applying migration `51af22178e16`; restoring dropped content requires the pre-migration backup.

The external planning loop is:

```text
Garmin + FIT + your notes -> Export for ChatGPT (day or single workout) -> Web AI
```

Plans live with the Web AI; nothing is imported back. Today's Training exports a whole day; any workout in Workout Log can be re-synced with its Garmin FIT file and exported on its own.

## Testing

Run the complete local suite with one command:

```bash
make test
```

The command is wired to run backend unit/integration tests, mocked AI-contract tests, frontend tests, TypeScript type-checking, backend/frontend linting, a production build, and an Alembic upgrade smoke test against a temporary database. Tests never require a live API key. Treat a release as verified only after this command exits successfully in the current checkout.

The suite covers Garmin source conversion, repeat sync, preservation of manual evidence, partial failures, migration and backup compatibility, plus existing running, climbing and plan-history rules. See [docs/training-engine.md](docs/training-engine.md) for expected rule behaviour.

## Backup, restore, and export

Use Settings to create a versioned full JSON backup, restore a compatible backup after validation, or export useful training tables as CSV. Backups include durable athlete data and omit secrets and temporary raw media. Restore is transactional: validation failure leaves the current database unchanged. Keep exported files somewhere outside `backend/data/` if they need independent retention.

Plan edits preserve revision snapshots, deleted planned sessions are soft-cancelled, and Garmin payload revisions preserve source history. Historical load/readiness tables from older versions remain migration-safe but are dormant in the simplified workflow. Profile/settings fields are current-value records unless a dedicated history table is present. Never use a copied SQLite file while the app is writing to it as a substitute for the supported backup flow.

## Demo data

Demo data is opt-in, visibly labelled, and removable without deleting real athlete records. It contains factual running, climbing and supporting strength examples for evaluating reports. It is never silently loaded in a normal profile.

## GitHub workflow

The intended private repository is `AlexJin02/adaptive-training-coach` on the `main` branch. Before creating or pushing it:

```bash
gh auth status
gh repo view AlexJin02/adaptive-training-coach
```

If it does not exist and authentication is available:

```bash
gh repo create AlexJin02/adaptive-training-coach --private --source=. --remote=origin
git branch -M main
git push -u origin main
gh repo view AlexJin02/adaptive-training-coach
```

Do not report repository creation or push success until the final `gh repo view` succeeds. GitHub authentication failure does not block local development, tests, or a local commit.

## Known limitations

- Garmin uses the existing local MCP installation; authentication and internet access are required for syncing, while saved data remains available offline.
- V1 is a single-athlete, trusted-host application with no user authentication. Both servers bind to loopback, and browser writes require a trusted Origin, but loopback does not isolate other accounts or processes on a shared computer. Do not run it on an untrusted multi-user host.
- File handlers enforce MIME/signature checks and 10 MiB screenshot / 25 MiB audio or restore limits after multipart parsing. An untrusted local process could still consume temporary-disk space while the web framework spools a request; this is another reason the V1 host must be trusted.
- Climbing grades are recorded labels; distances between grades are not treated as linear physiology.
- Legacy engine tables and endpoints remain for migration and backup compatibility but are not part of normal navigation, session saving, reporting, or plan importing.
