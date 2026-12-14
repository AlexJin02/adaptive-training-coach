# Data model

Current schema: Alembic revision `51af22178e16`; portable JSON schema 1.4. SQLite is the local source of truth. See [data-layer.md](data-layer.md) for Garmin normalization, deduplication and migration behavior.

## Measured and recorded evidence

| Table | Role and invariants |
| --- | --- |
| `garmin_activities` | One row per unique Garmin activity ID; native metres and timer/moving/elapsed seconds, local start time, UTC start, metrics, aggregate split summaries and workout prescriptions. Optional unique FK to a completed session. Exclusion prevents deleted workouts from being recreated. |
| `garmin_daily_metrics` | One row per Garmin calendar date; sleep stages/score, RHR, HRV/baseline/status, stress, Body Battery and steps. Independent section freshness and missing fields; failed requests do not erase previous measurements. |
| `provider_payloads` | Append-only raw source revisions, keyed by provider/kind/external ID/content hash; retrieval time and normalizer version retained. Contains personal source data, never authentication secrets. |
| `garmin_sync_runs` | Date range, start/end timestamps, status, counts and sanitized errors for each attempted sync. |
| `completed_sessions` | Factual workout date, optional start time, sport/type/title, duration minutes, optional RPE 1–10, session notes and subjective feedback. `UNCLASSIFIED` is valid for unclassified running imports. |
| `running_session_details` | Distance km, pace sec/km, HR, elevation m, total cadence spm, power W, previously recorded splits and intervals. Garmin source data and athlete observations remain separate. |
| `climbing_session_details`, `climbing_attempts` | Gym/crag, board/angle, optional grades and attempts/sends/style observations. Simplified mobile entry does not delete historical detailed evidence. |
| `strength_session_details`, `strength_sets` | Supporting work only; no separate strength goal or readiness state. |
| `imported_running_activities` | Historical Strava provenance only. No current Strava fetch/review API. Retained for evidence and older-backup compatibility. |
| `recovery_checkins` | Optional manual observations retained separately from Garmin wellness. |

Unknown measurements remain SQL NULL. Missing RPE is never filled from a provider training-effect label or an AI guess. Source model outputs such as Body Battery remain labelled Garmin observations, not independent physiological truth.

## Identity and plans

`athlete_profiles` contains the single athlete's editable configuration and reference goals. `goals` and `athlete_state_history` preserve goal selection and phase changes. Running and climbing are the primary sports.

`planned_sessions` and `planned_session_revisions` preserve planned prescriptions and revisions. Factual workouts can reference a plan without replacing its prescription. Garmin sync never selects a plan; an explicit Review action links one and appends a completed-status revision. Original imported plan text and parse results live in `imported_plans`; versioned monthly intent lives in `monthly_training_blocks`.

## Legacy engine and AI audit

`session_domain_stresses`, `fatigue_snapshots`, `readiness_snapshots`, `adaptation_events` and `weekly_reviews` remain for existing historical evidence and legacy API compatibility. Normal completed-session saving, Garmin sync and external-plan import do not run that coaching loop. Source Garmin training load is not written into deterministic-engine stress tables.

`media_imports` tracks optional screenshot/audio processing and confirmation. Temporary media is not a completed workout. `app_settings` contains application and legacy-engine configuration. API keys remain in backend configuration, outside portable backups.

## Removed features

Training Notes/coaching principles, running fitness/threshold estimates, TB2/route benchmarks and gym-set colour-progress tables are removed by migration. Their old Alembic migrations remain to support ordered upgrades. Session notes and factual climbing attempts are still training evidence.

## History and deletion

- Updated Garmin source content creates a new `provider_payloads` revision; the normalized source row reflects the latest usable non-null readings.
- Repeated syncs reuse activity IDs and existing workout links. Candidate ambiguity does not create a duplicate.
- Planned-session deletion is soft cancellation with revision history.
- Explicit completed-workout deletion removes its detail evidence and associated derived snapshots. A linked Garmin source becomes excluded and its FK becomes null. Raw source revisions remain auditable.
- Provider failed/missing responses keep old normalized values and mark their freshness; they do not silently zero them.
- Schema changes are Alembic migrations, never application-start `create_all` against a development database.

## Backup and restore

`create_backup` exports all current model tables with dates as ISO strings and enums as values. Host-local media paths are removed and raw-media retention is disabled in the backup. Secret credentials and raw media files are not included; raw Garmin JSON is included because it is training evidence.

Restore validates version, all required tables/columns, exactly one athlete profile and supported value types before transactional replacement. Unknown extra tables are rejected. Versions 1.0–1.3 may omit only the specifically introduced Garmin tables; their retired feature tables are ignored deliberately. Version 1.4 requires all current tables. Legacy Strava cadence conversion applies only to 1.0–1.2 backups, not 1.3+.

Settings offers workout/recovery CSV exports; API CSV exports also support Garmin activities, daily metrics and sync history. Exported backups contain personal training data and are not encrypted in this release.

Migration `51af22178e16` intentionally drops retired feature data. Downgrade restores schemas, not dropped records. Use a verified pre-migration SQLite online backup if those records must be recovered.
