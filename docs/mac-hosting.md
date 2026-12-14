# Mac hosting with Cloudflare

Open **https://training.zjin.dev** and sign in with **Alexyang021225@gmail.com**
using the Cloudflare sign-in button. The Access policy covers the entire hostname,
including the API. No phone VPN is needed. Local access stays at http://127.0.0.1:8000;
the existing Tailscale address also remains available.

Cloudflare Tunnel `adaptive-training-coach-mac` connects to `http://127.0.0.1:8000`.
React, FastAPI, SQLite, Garmin MCP and FIT processing all still run on this Mac.
Cloudflare provides HTTPS and the authentication gate; no database was moved to Cloudflare.
Tunnel and Access use the Free plan. Domain renewal, electricity, and any existing
OpenAI usage are separate costs.

## Startup and availability

The app, tunnel and AC-only sleep prevention use per-user launchd services. They restart
after an unexpected exit and start **after signing in to macOS**. Following a reboot,
unlock FileVault and sign in locally before expecting remote access. Keep the Mac
connected to power and the internet, with its lid open. The display may sleep or lock;
`caffeinate -s` prevents system sleep only while connected to power. Shutdown, logout,
manual sleep, or closing the lid can interrupt hosting. Do not enable automatic login.

Reinstall the existing services if necessary:

```bash
bash scripts/macos/install-autostart.sh
bash scripts/macos/install-cloudflare.sh
```

The tunnel credential is stored with mode 600 in
`~/Library/Application Support/Adaptive Training Coach/cloudflare/tunnel-token`.
Never commit or share it. Manage the hostname route and allowed email in the Cloudflare
dashboard; keep Access protection enabled before publishing any additional hostname.

## Data and maintenance

The authoritative data remains in
`~/Library/Application Support/Adaptive Training Coach/data/`:
`training_coach.db`, `garmin_fit/`, and `media/`. The `current` runtime uses this same data.
Back up this directory with Time Machine; use the app's JSON export for a portable
training-data backup. A JSON export is not a copy of raw FIT or media files.
For a standalone live SQLite backup, use SQLite's backup API rather than copying only
the database while it is being written. Preserve `.env` separately in a secure backup.

After code updates, build and stage using the existing `make build` and
`bash scripts/macos/restart-app.sh` workflow. After only changing the installed `.env`,
restart the app with:

```bash
launchctl kickstart -k "gui/$(id -u)/com.adaptive-training-coach.app"
```

Check the local API and launchd services:

```bash
curl -f http://127.0.0.1:8000/api/v1/health
launchctl print "gui/$(id -u)/com.adaptive-training-coach.tunnel"
pmset -g assertions
```

Logs live beside the database: `app-background.log` and `cloudflared.log`.
Update cloudflared occasionally with `brew upgrade cloudflared`, then restart its job
with `launchctl kickstart -k "gui/$(id -u)/com.adaptive-training-coach.tunnel"`.

To stop remote hosting without touching training data:

```bash
launchctl bootout "gui/$(id -u)/com.adaptive-training-coach.tunnel"
launchctl disable "gui/$(id -u)/com.adaptive-training-coach.tunnel"
```

Use the same two commands with `com.adaptive-training-coach.keep-awake` to restore normal
AC sleep behaviour. Running the installer enables both jobs again.

On iPhone, use Safari and grant microphone access when recording. Audio and screenshot
extraction require the existing backend OpenAI configuration; extracted results remain
previews until confirmed. Garmin sync uses the Mac's existing MCP credentials and runs
even when the phone is elsewhere, provided the Mac remains online.

## Deployment verification (14 December 2026)

- Authenticated access through the Cloudflare account works; unauthenticated API calls
  are denied. The allow policy contains only `Alexyang021225@gmail.com`.
- App, tunnel and AC sleep-prevention launchd jobs are running with automatic restart.
  Restarting the app preserved 108 completed sessions and all 92 FIT ZIP archives.
  A retained FIT archive was parsed successfully. SQLite integrity checks passed.
- A verified SQLite backup was saved under `data/backups/cloudflare-verified-20261214-090813.db`.
- Garmin sync through the public HTTPS UI succeeded. A synthetic audio upload through
  authenticated HTTPS returned the exact expected transcript without saving a workout.
- The old `gpt-5-mini` image model returned `model_not_found`. OpenAI's
  [deprecation schedule](https://developers.openai.com/api/docs/deprecations) lists its
  shutdown on 11 December 2026. Text/image defaults now use the recommended replacement
  `gpt-6.1-terra`; extraction uses configurable `OPENAI_EXTRACTION_REASONING_EFFORT=low`.
  Provider errors now expose the underlying reason. The existing transcription model is unchanged.

These browser checks do not replace a real iPhone microphone/permission check or a full
Mac reboot test. No reboot was performed during deployment.

## Handoff status (14 December 2026, Claude review of Codex deployment)

**Status: deployed; no code or configuration changes were needed in this review.**

Independently re-checked on the Mac:
- `https://training.zjin.dev/` and `/api/v1/health` redirect unauthenticated requests to the
  Cloudflare Access login (team `empty-cake-0124`). `finance.zjin.dev` was not touched.
- Local `http://127.0.0.1:8000`: health OK; 108 completed sessions; latest run 2026-12-13;
  Garmin status 92 activities / 283 daily rows, today's recovery synced 09:03; FIT backfill
  92/92 at parser v5; AI capabilities configured (text/vision `gpt-6.1-terra`,
  transcription `gpt-4o-mini-transcribe`). `gpt-6.1-terra` matches OpenAI's listed replacement
  for `gpt-5-mini` (shut down 2026-12-11).

Not re-verified here (Codex verified earlier today): signed-in HTTPS access, remote Garmin sync,
remote transcription. The reviewer's browser could not complete the Cloudflare login.

### Everyday commands

| Task | Command |
|---|---|
| Restart app after code update | `make build && bash scripts/macos/restart-app.sh` |
| Restart app after `.env` change | `launchctl kickstart -k "gui/$(id -u)/com.adaptive-training-coach.app"` |
| Restart tunnel | `launchctl kickstart -k "gui/$(id -u)/com.adaptive-training-coach.tunnel"` |
| Reinstall all services | `bash scripts/macos/install-autostart.sh && bash scripts/macos/install-cloudflare.sh` |
| Check | `curl -f http://127.0.0.1:8000/api/v1/health`; `pmset -g assertions` |

### Remaining issues

1. **Reboot test not done.** Restart the Mac, sign in, then open `https://training.zjin.dev` on the
   phone. Services are per-user launchd jobs, so they start only after macOS login.
2. **Transcription model deprecation.** OpenAI lists `gpt-4o-mini-transcribe` for shutdown on
   2027-02-26 (2025-03-20 snapshot on 2027-01-20); replacement `gpt-transcribe`. Change
   `OPENAI_TRANSCRIBE_MODEL` in `.env`, restage, and test one voice note before January 2027.
3. **iPhone microphone permission** in Safari has not been tested end to end.
4. **Stale copies in the project folder.** `backend/data/` (database dated 2026-12-09, 23 FIT files)
   is no longer used; live data is in Application Support. Do not restore from it. If an older
   login item `~/Applications/Adaptive Training Coach.app` exists (from an earlier autostart
   script), it is harmless (it only kickstarts the launchd job) and can be removed in
   System Settings → General → Login Items.
5. **Uncommitted work.** About 70 modified and many untracked files (Garmin data layer, FIT
   analysis, deployment scripts) are not committed to Git. Commit when convenient; never commit
   `.env`, `backend/data/` or the tunnel token.
