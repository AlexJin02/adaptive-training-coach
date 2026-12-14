# Product contract: Garmin data layer

This revision implements a local-first, single-athlete factual training system for running (climbing was removed from the UI in November 2026; its rows are kept). Layer 1 is the active development scope. Performance analysis, coaching policies, adaptive planning and LLM coaching explanations are later work; dormant legacy code is not a claim that those layers are complete.

## Current navigation

| Page | Acceptance |
| --- | --- |
| Today's Training | Today's completed training (Garmin run overview) and last night's recovery, with Sync Garmin, a sleep detail view and Export for ChatGPT. No plans. |
| Calendar | Review only, running only. Week view (Apple-style time grid: each run placed by start time and duration; untimed runs in an all-day row) or month view (with a weekly total column), prev/next/Today navigation, and an overview of distance, time, runs, average pace, elevation and longest run against the previous period (the current period is compared with the same elapsed days). Below: one trend chart over rolling windows ending today (7 days and 30 days as daily bars with a rolling 7-day total; 3 and 12 months as rolling 7-day blocks with a rolling 4-week average), metric selectable, never pinned to calendar months; then resting HR, HRV and sleep trends with a daily table. Planned sessions were removed; their legacy tables stay in the database. Below the trends: time in heart-rate zones per rolling 7 days (Friel LTHR zones; LTHR from Settings or the watch). |
| Workout Log | Runs only: direct Garmin measurements, full lap table and FIT analysis; optional RPE/type/feedback review; per-run Garmin FIT sync and ChatGPT export; manual entry for a run without a watch. Unknown RPE stays unknown. Each Garmin run also shows FIT charts (pace, HR with zone bands, elevation, cadence, power, form metrics; by distance or time) and a comparison with similar runs (same rep structure for intervals; same type and ±20% distance for steady runs) or any run picked by hand. |
| Records | Best efforts (400 m to marathon) found inside every run from FIT records: all time, last 12 months, last 90 days, top 5 and a progression chart. |
| Data Sources | Show local source coverage and sync status; sync recent 28 days or a date range up to 31 days; expose unavailable/stale readings. |
| Export for ChatGPT | On Today's Training: fixed-format daily Markdown (`GARMIN_TRAINING_HANDOFF_V3`, running only) with runs, every lap, FIT halves and strides, recent history, weekly volume, recovery and athlete input. Copy or download; no invented assessment. Weekly/monthly reports and plan import were removed. |
| Settings | Athlete reference goals, optional provider capabilities, local backup/restore/export and explicit demo data. |

Training Notes and Progress are removed products, including their dedicated APIs, processing code and stored feature data. Session notes, training feedback, factual attempts and plan history remain.

## Evidence contract

- Garmin Personal MCP is the current automated running/wellness source. Strava is historical provenance only.
- Preserve raw source revisions and normalized native measurements. Garmin summary segments must never masquerade as per-lap data.
- Sync may save objective provider data directly. Screenshot, natural-language and transcript-derived content still require editable preview and explicit confirmation.
- Never infer missing RPE, run type, sleep or HRV. A Garmin run can be recorded as UNCLASSIFIED with RPE null.
- Idempotent sync must preserve manually recorded RPE, feedback and plan links. Ambiguous existing-workout matches require an explicit choice.
- No sync result may claim full success when a section failed, source dates are missing or detail work remains deferred.
- Running is the only sport the app records.

## Planning and AI boundary

A model may explain recorded facts or prepare proposals, but cannot silently change phases or plans. The external planning workflow is `daily handoff -> external AI`; plans are not imported back. Core data logging, Garmin integration, reports and backup do not require an OpenAI key.

See [data-layer.md](data-layer.md) for the Local Fitness comparison, exact source coverage and deferred functionality. See [training-engine.md](training-engine.md) for legacy rule documentation; those heuristics are not medical or physiological facts.

## Verification

Run `make test` before handoff. It includes network-free backend/frontend tests, typed API checks, lint, a production build and temporary-database migration verification. Schema upgrades must preserve completed workouts and plan history while explicitly removing only the retired feature data. A pre-migration backup is required for recovering intentionally dropped content.
