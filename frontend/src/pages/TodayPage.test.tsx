import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { CapabilityProvider } from '../app/CapabilityProvider'
import { localIsoDate } from '../lib/format'
import { capabilitiesOff, emptyRecovery } from '../test/fixtures'
import type { RecoverySnapshot } from '../types'
import { TodayPage } from './TodayPage'

afterEach(() => { vi.unstubAllGlobals() })

const lap = (index: number, distance: number, seconds: number) => ({ lap: index, start_time_utc: null, timer_seconds: seconds, elapsed_seconds: seconds, cumulative_timer_seconds: seconds * index, distance_m: distance, average_pace_seconds_per_km: seconds / (distance / 1000), grade_adjusted_pace_seconds_per_km: null, average_hr: 150 + index, max_hr: 160 + index, average_power_w: 300, max_power_w: 400, average_cadence_spm: 178, average_ground_contact_time_ms: 240, average_stride_length_m: 1.1, average_vertical_oscillation_cm: 8.1, average_vertical_ratio_percent: 7.5, total_ascent_m: 2, total_descent_m: 1, intensity: 'active', lap_trigger: 'distance', workout_step_index: null })

function recovery(today: string): RecoverySnapshot {
  return {
    ...emptyRecovery(today),
    available: true,
    sleep: { ...emptyRecovery(today).sleep, total_seconds: 29820, deep_seconds: 5280, light_seconds: 17400, rem_seconds: 7140, awake_seconds: 3120, score: 63, score_qualifier: 'FAIR', start_local: `${today}T23:04`, end_local: `${today}T08:13`, average_hr: 54 },
    hrv: { last_night_average: 51, last_night_5min_high: 88, weekly_average: 46, baseline_low: 40, baseline_high: 55, status: 'BALANCED' },
    resting_hr: 49,
    body_battery: { sleep_charge: 74, max: 93, min: 25 },
    previous_7_days: { days_with_data: 7, resting_hr_average: 51, sleep_seconds_average: 27000, sleep_score_average: 70, hrv_last_night_average: 47 },
  }
}

it('shows today’s Garmin run overview, last night’s recovery and no plan', async () => {
  const today = localIsoDate()
  const review = { id: 31, external_activity_id: '987654', date: today, title: 'Morning Run', distance_km: 10.8, timer_seconds: 3210, elapsed_seconds: 3222, moving_seconds: 3200, metrics: {}, split_summaries: [], workouts: [], completed_session: null, link_status: 'CREATED', candidate_session_ids: [], suggested_plans: [], needs_review: true, detail_synced_at: null }
  const run = { id: 50, date: today, start_time: '07:15', workout_kind: 'RUNNING', session_type: 'UNCLASSIFIED', title: 'Morning Run', duration_minutes: 53.5, distance_km: 10.8, average_pace_seconds_per_km: 297, average_hr: 164, max_hr: 181, cadence: 178, rpe: null, objective_source: 'GARMIN', garmin_timer_seconds: 3210, garmin_metrics: { grade_adjusted_pace_seconds_per_km: 293, power_w: 310 }, garmin_laps: [lap(1, 1000, 300), lap(2, 1000, 290)], garmin_review: review }
  const body = { date: today, sessions: [run], unlinked_garmin_runs: [], recovery: recovery(today), garmin: { available: true, last_sync: null } }
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => new Response(JSON.stringify(String(input).includes('/capabilities') ? capabilitiesOff : body), { status: 200, headers: { 'Content-Type': 'application/json' } })))
  const user = userEvent.setup()
  render(<MemoryRouter><CapabilityProvider><TodayPage /></CapabilityProvider></MemoryRouter>)

  expect(await screen.findByText('Morning Run')).toBeInTheDocument()
  expect(screen.queryByText(/TODAY'S PLAN/i)).not.toBeInTheDocument()
  expect(screen.getByText('10.80 km')).toBeInTheDocument()
  expect(screen.getByText('53:30')).toBeInTheDocument()
  expect(screen.getByText('4:53 /km')).toBeInTheDocument()
  expect(screen.getByText('2 laps')).toBeInTheDocument()
  expect(screen.getByText('8h 17m')).toBeInTheDocument()
  expect(screen.getByText('51 ms')).toBeInTheDocument()
  expect(screen.getByText('−2 bpm vs 7-day avg')).toBeInTheDocument()
  expect(screen.getByText('+74')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Sync Garmin' })).toBeEnabled()
  await user.click(screen.getByRole('button', { name: 'Add run type / RPE' }))
  const dialog = screen.getByRole('dialog', { name: 'Post-Run Review' })
  expect(within(dialog).queryByLabelText(/Calendar plan/)).not.toBeInTheDocument()
})

it('syncs recent Garmin days from Today and reports the result', async () => {
  const today = localIsoDate()
  const calls: string[] = []
  const empty = { date: today, sessions: [], unlinked_garmin_runs: [], recovery: emptyRecovery(today), garmin: { available: true, last_sync: null } }
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    calls.push(`${init?.method ?? 'GET'} ${url} ${String(init?.body ?? '')}`)
    const body = url.includes('/integrations/garmin/sync') ? { id: 1, status: 'SUCCESS', start_date: today, end_date: today, started_at: '', completed_at: null, counts: { activities: 1, laps: 1, days: 3 }, errors: [] } : empty
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
  const user = userEvent.setup()
  render(<MemoryRouter><TodayPage /></MemoryRouter>)
  expect(await screen.findByText('No run yet today.')).toBeInTheDocument()
  expect(screen.getByText(/No Garmin sleep or recovery data/)).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Sync Garmin' }))
  expect(await screen.findByText(/1 run checked, 1 lap file read, 3 days of recovery data/)).toBeInTheDocument()
  expect(calls.some((call) => call.startsWith('POST') && call.includes('/integrations/garmin/sync') && call.includes(`"end":"${today}"`))).toBe(true)
})

it('exports the day as fixed-format Markdown and copies it', async () => {
  const today = localIsoDate()
  const markdown = '# GARMIN_TRAINING_HANDOFF_V2\n\n- REPORT_MODE: DAY'
  const empty = { date: today, sessions: [], unlinked_garmin_runs: [], recovery: emptyRecovery(today), garmin: { available: true, last_sync: null } }
  const requested: string[] = []
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    requested.push(url)
    if (url.includes('/handoff/daily')) return new Response(markdown, { status: 200, headers: { 'Content-Type': 'text/plain' } })
    return new Response(JSON.stringify(empty), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }))
  const user = userEvent.setup()
  render(<MemoryRouter><TodayPage /></MemoryRouter>)
  await user.click(await screen.findByRole('button', { name: 'Export for ChatGPT' }))
  const dialog = within(screen.getByRole('dialog', { name: 'Export for ChatGPT' }))
  expect(await dialog.findByLabelText('Export preview')).toHaveValue(markdown)
  expect(requested.some((url) => url.includes(`/handoff/daily?date=${today}`))).toBe(true)
  await user.click(dialog.getByRole('button', { name: 'Copy' }))
  expect(await navigator.clipboard.readText()).toBe(markdown)
  expect(await dialog.findByRole('button', { name: 'Copied ✓' })).toBeInTheDocument()
})

it('opens last night’s sleep detail from the recovery card', async () => {
  const today = localIsoDate()
  const snapshot = recovery(today)
  const night = { ...snapshot, score_components: [{ key: 'remPercentage', label: 'REM', qualifier: 'EXCELLENT', value: 24, optimal_start: 21, optimal_end: 31 }], sleep_need: { baseline_minutes: 480, actual_minutes: 540, feedback: 'HIGHLY_INCREASED', training_feedback: 'HIGH_ACWR_AND_CHRONIC', hrv_adjustment: 'NO_CHANGE', sleep_history_adjustment: 'INCREASING' }, nap_seconds: 0, insight: null, personalized_insight: null, breathing_disruption: 'NONE', hrv_feedback: null, hrv_readings: [{ time_local: `${today}T01:00:00`, hrv: 48 }, { time_local: `${today}T03:00:00`, hrv: 55 }], previous_nights: [] }
  const body = { date: today, sessions: [], unlinked_garmin_runs: [], recovery: snapshot, garmin: { available: true, last_sync: null } }
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => new Response(JSON.stringify(String(input).includes('/recovery/night') ? night : body), { status: 200, headers: { 'Content-Type': 'application/json' } })))
  const user = userEvent.setup()
  render(<MemoryRouter><TodayPage /></MemoryRouter>)
  await user.click(await screen.findByRole('button', { name: 'Sleep & recovery details' }))
  const dialog = within(screen.getByRole('dialog', { name: 'Sleep & recovery' }))
  expect(await dialog.findByText('Sleep score breakdown')).toBeInTheDocument()
  expect(dialog.getByText('21–31%')).toBeInTheDocument()
  expect(dialog.getByText('9h 00m (baseline 8h 00m)')).toBeInTheDocument()
  expect(dialog.getByRole('img', { name: 'Overnight HRV readings' })).toBeInTheDocument()
})
