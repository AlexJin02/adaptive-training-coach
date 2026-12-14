# Architecture

Adaptive Training Coach is a local, single-athlete FastAPI + React application. SQLAlchemy/SQLite owns durable data; Alembic owns schema changes. The current active workflow is factual logging and external-plan review. Legacy coaching calculations remain isolated and are not triggered by Garmin sync or ordinary workout saves.

```mermaid
flowchart LR
    G[Garmin Personal MCP] --> C[Backend MCP client]
    C --> I[Garmin ingestion service]
    I --> P[Versioned source payloads]
    I --> N[Activities and daily metrics]
    N --> W[Completed workout evidence]
    U[Mobile and desktop React] --> A[Typed FastAPI routes]
    A --> S[Application services]
    S --> I
    S --> W
    W --> R[Daily ChatGPT handoff]
    N --> R
    S --> H[Plan previews and history]
    S -. optional extraction .-> AI[Backend AI adapters]
```

## Boundaries

- `app/api.py`: validation, HTTP status and service dispatch; no direct database operations.
- `app/services/garmin_mcp.py`: backend-only stdio MCP lifecycle, read-tool allowlist, per-call timeout and sanitized errors. Authentication stays with the existing Garmin MCP installation.
- `app/services/garmin_normalization.py`: pure provider-to-storage conversions with explicit units and null handling.
- `app/services/garmin.py`: bounded date-range fetch, pagination, detail cache, source snapshots, reconciliation, durable sync audit and manual review.
- `app/models.py`: provider data, factual training, plan and legacy-history models.
- `app/services/handoff.py`: deterministic daily Markdown handoff (`GET /handoff/daily`) — runs, laps, FIT halves and strides, 7-day history, 4-week volume, recovery, climbing, athlete input and data-quality notes.
- `app/services/today.py`: Today read model (completed sessions and last night's Garmin recovery).
- `app/ai/`: optional screenshot/text/audio adapters and legacy typed proposal contracts. No provider calls or credentials in React.
- `app/training_engine/`: isolated legacy deterministic heuristics; no network, database or React calculations.
- `frontend/src/api/`: typed client; `pages/`: factual views and explicit confirmation flows.

## Sync transaction

Create and commit a RUNNING audit record, fetch remote data outside a database write transaction, then merge normalized evidence and source revisions. Each activity uses a savepoint so malformed records can be skipped without partial writes. Commit the completed audit and evidence together. On an unexpected failure, roll back evidence writes and persist a FAILED audit. Independent unavailable wellness sections produce PARTIAL results while preserving prior observations.

The process uses a local thread lock; this deployment assumes a single backend process. Database uniqueness also prevents duplicate activity IDs, payload revisions and two Garmin activities linking the same workout. This is not a distributed scheduler or a multi-athlete service.

## Source and athlete evidence

Garmin metres and seconds remain on native source rows; Workout Log receives km and timer minutes. RPE/type/feedback are athlete observations and survive sync. Ambiguous matching waits for a user choice. A plan is completed only by explicit athlete linkage, with a revision, not by source ingestion.

The source snapshot can contain aggregates not exposed as UI metrics. Per-lap data comes from the original activity file: sync calls the MCP `garmin_download_activity` tool, which saves the ZIP/.fit under `backend/data/garmin_fit/` (`GARMIN_MCP_DOWNLOAD_DIR`), and `app/services/garmin_fit.py` parses its lap messages (time, distance, pace, HR, power, cadence, GCT, stride, vertical oscillation/ratio). Garmin does not write per-lap GAP to the file, so lap GAP is an estimate from FIT altitude records (Minetti 2002) and is labelled as such; activity-level GAP is Garmin's own value. Files are kept as source evidence and each parsed lap set is snapshotted as a `fit_laps` provider payload. Historical previously recorded laps remain labelled accordingly.

## Removed and deferred capabilities

Training Notes and Progress pages, their service/API/AI-processing code and dedicated tables are removed. Historical migrations and portable-backup compatibility recognize those retired tables. Running/climbing sessions, plan revisions and athlete reference goals remain.

Garmin storage is Layer 1. Analytics, policy decisions, adaptive scheduling and coaching explanations are separate later layers. See [data-layer.md](docs/data-layer.md) and [data-model.md](docs/data-model.md).
