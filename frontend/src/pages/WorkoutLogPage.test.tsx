import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { CapabilityProvider } from '../app/CapabilityProvider'
import { WorkoutLogPage } from './WorkoutLogPage'
import { capabilitiesOff, installFetchMock } from '../test/fixtures'

describe('running workout log', () => {
  beforeEach(() => { installFetchMock() })
  afterEach(() => { vi.unstubAllGlobals() })

  it('adds a run without a watch using the manual run form', async () => {
    const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const body = url.includes('/capabilities') ? capabilitiesOff
        : url.includes('/completed-sessions') && init?.method === 'POST' ? { id: 42 }
          : { items: [], total: 0 }
      return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
    })
    vi.stubGlobal('fetch', mock)
    const user = userEvent.setup()
    render(<MemoryRouter><CapabilityProvider><WorkoutLogPage /></CapabilityProvider></MemoryRouter>)
    await user.click(await screen.findByRole('button', { name: 'Add run without watch' }))
    const dialog = within(screen.getByRole('dialog', { name: 'Add a run without a watch' }))
    expect(dialog.getByText('Runs normally come from Garmin')).toBeInTheDocument()
    expect(dialog.queryByLabelText('Activity')).not.toBeInTheDocument()
    expect(dialog.queryByLabelText(/planned session/i)).not.toBeInTheDocument()
    expect(within(dialog.getByLabelText('Run type')).getAllByRole('option').map((option) => option.getAttribute('value'))).toEqual(['EASY', 'LONG_RUN', 'QUALITY', 'RACE', 'UNCLASSIFIED'])
    expect(dialog.getByLabelText(/^Duration/)).toHaveAttribute('inputmode', 'text')
    expect(dialog.getByLabelText(/RPE \(1–10\)/)).toHaveValue(null)
    await user.clear(dialog.getByLabelText(/^Duration/))
    await user.type(dialog.getByLabelText(/^Duration/), '42:30')
    await user.type(dialog.getByLabelText('Distance (km)'), '8.2')
    await user.click(dialog.getByRole('button', { name: 'Save run' }))
    await waitFor(() => expect(mock.mock.calls.some(([input, init]) => String(input).includes('/completed-sessions') && init?.method === 'POST')).toBe(true))
    const post = mock.mock.calls.find(([input, init]) => String(input).includes('/completed-sessions') && init?.method === 'POST')
    const payload = JSON.parse(String(post?.[1]?.body)) as Record<string, unknown>
    expect(payload).toMatchObject({ workout_kind: 'RUNNING', duration_minutes: 42.5, distance_km: 8.2 })
    expect(payload.rpe ?? null).toBeNull()
  })

  it('reviews saved Garmin measurements without inventing RPE or offering plan links', async () => {
    const imported = { id: 31, external_activity_id: '987654', date: '2026-08-24', title: 'Morning Run', distance_km: 10, timer_seconds: 3000, elapsed_seconds: 3100, moving_seconds: 2990, metrics: { cadence: 178, average_hr: 145, power_w: 305 }, split_summaries: [{ splitType: 'INTERVAL_ACTIVE' }], workouts: [], completed_session: { id: 50, session_type: 'UNCLASSIFIED', rpe: null }, link_status: 'CREATED', needs_review: true, candidate_session_ids: [], suggested_plans: [{ id: 8, title: 'Threshold 4 x 8' }], detail_synced_at: null }
    const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const body = url.includes('/capabilities') ? { ...capabilitiesOff, garmin_sync_available: true }
        : url.includes('/runs/31/review') && init?.method === 'POST' ? { id: 50 }
          : url.includes('/runs/inbox') ? { items: [imported], total: 1 } : { items: [] }
      return new Response(JSON.stringify(body), { status: 200 })
    })
    vi.stubGlobal('fetch', mock)
    const user = userEvent.setup()
    render(<MemoryRouter><CapabilityProvider><WorkoutLogPage /></CapabilityProvider></MemoryRouter>)
    await user.click(await screen.findByRole('button', { name: 'Complete Review' }))
    const review = within(screen.getByRole('dialog', { name: 'Post-Run Review' }))
    expect(review.getByText('305 W')).toBeInTheDocument()
    expect(review.getByText('Pending')).toBeInTheDocument()
    expect(review.getByLabelText('Run type')).toHaveValue('UNCLASSIFIED')
    expect(review.queryByLabelText(/Calendar plan/)).not.toBeInTheDocument()
    expect(review.getByRole('button', { name: 'Save review' })).toBeEnabled()
    await user.selectOptions(review.getByLabelText('Run type'), 'QUALITY')
    await user.click(review.getByRole('button', { name: '7' }))
    await user.type(review.getByPlaceholderText(/前半程很輕鬆/), '心肺受控。')
    await user.click(review.getByRole('button', { name: 'Save review' }))
    await waitFor(() => expect(mock.mock.calls.some(([input]) => String(input).includes('/runs/31/review'))).toBe(true))
    const post = mock.mock.calls.find(([input]) => String(input).includes('/runs/31/review'))
    const sent = JSON.parse(String(post?.[1]?.body)) as Record<string, unknown>
    expect(sent).toMatchObject({ session_type: 'QUALITY', rpe: 7, subjective_feedback_text: '心肺受控。', subjective_feedback_source: 'TEXT' })
    expect(sent).not.toHaveProperty('planned_session_id')
  })

  it('shows partial Garmin sync as a warning and reports deferred detail', async () => {
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      const body = url.includes('/capabilities') ? { ...capabilitiesOff, garmin_sync_available: true }
        : url.includes('/integrations/garmin/sync') ? { status: 'PARTIAL', counts: { activities: 3, days: 12, details_deferred: 2 }, errors: ['Sleep unavailable'] } : { items: [], total: 0 }
      return new Response(JSON.stringify(body), { status: 200 })
    }))
    const user = userEvent.setup()
    render(<MemoryRouter><CapabilityProvider><WorkoutLogPage /></CapabilityProvider></MemoryRouter>)
    const sync = await screen.findByRole('button', { name: 'Sync Garmin' })
    await waitFor(() => expect(sync).toBeEnabled())
    await user.click(sync)
    const notice = await screen.findByText(/Sleep unavailable/)
    expect(notice.closest('.inline-notice')).toHaveClass('notice-warning')
    expect(notice).toHaveTextContent('activity files are pending')
  })

  it('shows Garmin sync API errors as warnings', async () => {
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/capabilities')) return new Response(JSON.stringify({ ...capabilitiesOff, garmin_sync_available: true }), { status: 200 })
      if (url.includes('/integrations/garmin/sync')) return new Response(JSON.stringify({ detail: 'Garmin authentication unavailable' }), { status: 503 })
      return new Response(JSON.stringify({ items: [], total: 0 }), { status: 200 })
    }))
    const user = userEvent.setup()
    render(<MemoryRouter><CapabilityProvider><WorkoutLogPage /></CapabilityProvider></MemoryRouter>)
    const sync = await screen.findByRole('button', { name: 'Sync Garmin' })
    await waitFor(() => expect(sync).toBeEnabled())
    await user.click(sync)
    expect((await screen.findByText('Garmin authentication unavailable')).closest('.inline-notice')).toHaveClass('notice-warning')
  })

  it('shows Garmin run summary and the full lap table, and edits only athlete observations', async () => {
    const lap = { lap: 1, start_time_utc: null, timer_seconds: 245, elapsed_seconds: 246, cumulative_timer_seconds: 245, distance_m: 1000, average_pace_seconds_per_km: 245, grade_adjusted_pace_seconds_per_km: 243, average_hr: 158, max_hr: 166, average_power_w: 331, max_power_w: 402, average_cadence_spm: 182, average_ground_contact_time_ms: 236, average_stride_length_m: 1.34, average_vertical_oscillation_cm: 8.6, average_vertical_ratio_percent: 6.4, total_ascent_m: 3, total_descent_m: 2, intensity: 'active', lap_trigger: 'distance', workout_step_index: null }
    const session = { id: 60, date: '2026-11-26', start_time: '11:28', workout_kind: 'RUNNING', session_type: 'QUALITY', title: 'Track 6x1k', duration_minutes: 54, distance_km: 11.2, rpe: 7, objective_source: 'GARMIN', garmin_activity_id: '25096342432', garmin_record_id: 4, garmin_timer_seconds: 3240, garmin_metrics: { grade_adjusted_pace_seconds_per_km: 287, max_power_w: 455, ground_contact_time_ms: 241, stride_length_cm: 118, hr_time_in_zone_3_seconds: 900 }, garmin_laps: [lap, { ...lap, lap: 2, intensity: 'rest', cumulative_timer_seconds: 335, timer_seconds: 90, distance_m: 250 }], garmin_laps_meta: { gap_method: 'MINETTI_2002_FIT_RECORDS', analysis: { samples: 3240, halves: [], stride_baseline_pace_seconds_per_km: 330, strides: [{ stride: 1, start_km: 8.67, start_timer_seconds: 2800, fast_seconds: 15, best_6s_pace_seconds_per_km: 190, recovery_seconds: 94, recovery_until: 'NEXT', jog_seconds: 92, jog_pace_seconds_per_km: 352, max_hr_within_15s: 161 }] } }, splits: [], interval_blocks: [], climbing_attempts: [], strength_sets: [], subjective_feedback_source: 'NONE', notes: '' }
    const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const body = url.includes('/capabilities') ? capabilitiesOff
        : url.includes('/runs/4/review') && init?.method === 'POST' ? { ...session, title: 'Track 6 x 1 km' }
          : url.includes('/completed-sessions/60/streams') ? { session_id: 60, points: 3, series: { t: [0, 1, 2], d: [0, 0.5, 1], pace: [250, 245, 240], hr: [150, 155, 160], elevation: [5, 6, 7] }, laps: [{ lap: 1, start_km: 0, end_km: 1 }], zones: [], zone_seconds: [], lactate_threshold_hr: null }
          : url.includes('/completed-sessions/60/similar') ? { mode: 'CONTINUOUS', rep_detection: null, rule: 'Steady runs of the same run type within ±20% of this run’s distance.', reference: { session_id: 60, date: '2026-11-26', title: 'Track 6x1k', session_type: 'QUALITY', distance_km: 11.2, timer_seconds: 3240, pace_seconds_per_km: 289, grade_adjusted_pace_seconds_per_km: 287, average_hr: 158, metres_per_beat: 1.31, decoupling_percent: 2, cadence_spm: 182, power_w: 331, temperature_c: null, rpe: 7, reps: [] }, matches: [], extra: null, total_matches: 0 }
          : url.includes('/integrations/garmin/runs/inbox') ? { items: [], total: 0 } : { items: [session], total: 1 }
      return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
    })
    vi.stubGlobal('fetch', mock)
    const user = userEvent.setup()
    render(<MemoryRouter><CapabilityProvider><WorkoutLogPage /></CapabilityProvider></MemoryRouter>)
    await user.click(await screen.findByRole('button', { name: 'View Track 6x1k' }))
    const dialog = within(screen.getByRole('dialog'))
    expect(await dialog.findByRole('img', { name: 'Pace over distance' })).toBeInTheDocument()
    expect(await dialog.findByText('No similar runs yet. Pick any run below to compare side by side.')).toBeInTheDocument()
    expect(dialog.getByText('4:47 /km')).toBeInTheDocument()
    expect(dialog.getByText('1.18 m')).toBeInTheDocument()
    const table = within(dialog.getAllByRole('table')[0]!)
    expect(table.getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['Lap', 'Time', 'Cumulative', 'Distance', 'Avg pace', 'Avg GAP*', 'Avg HR', 'Max HR', 'Avg W', 'Max W', 'Cadence', 'GCT', 'Stride', 'V. osc.', 'V. ratio'])
    expect(table.getAllByRole('row')).toHaveLength(3)
    expect(dialog.getByText('Strides · 1')).toBeInTheDocument()
    expect(dialog.getByText('8.67 km')).toBeInTheDocument()
    expect(dialog.getByText('3:10 /km')).toBeInTheDocument()
    expect(table.getAllByText('4:03 /km')).toHaveLength(2)
    expect(table.getByText('5:35')).toBeInTheDocument()
    expect(table.getAllByText('1.34')).toHaveLength(2)
    await user.click(dialog.getByRole('button', { name: 'Edit run' }))
    expect(screen.queryByLabelText(/^Duration/)).not.toBeInTheDocument()
    await user.clear(screen.getByLabelText('Title'))
    await user.type(screen.getByLabelText('Title'), 'Track 6 x 1 km')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(mock.mock.calls.some(([input]) => String(input).includes('/runs/4/review'))).toBe(true))
    const post = mock.mock.calls.find(([input]) => String(input).includes('/runs/4/review'))
    expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({ title: 'Track 6 x 1 km', session_type: 'QUALITY', rpe: 7 })
  })

  it('opens a requested run, lists only runs and filters by date and run type', async () => {
    const sessions = [
      { id: 50, date: '2026-08-24', workout_kind: 'RUNNING', session_type: 'QUALITY', title: 'Track Repeats', duration_minutes: 54, rpe: 7 },
      { id: 52, date: '2026-08-22', workout_kind: 'RUNNING', session_type: 'EASY', title: 'Recovery Jog', duration_minutes: 35, rpe: 2 },
      { id: 51, date: '2026-08-23', workout_kind: 'CLIMBING', session_type: 'BOARD', title: 'TB2 Session', duration_minutes: 90, rpe: 8 },
    ]
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const body = String(input).includes('/capabilities') ? capabilitiesOff : String(input).includes('/integrations/garmin/runs/inbox') ? { items: [], total: 0 } : { items: sessions }
      return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    const user = userEvent.setup()
    render(<MemoryRouter initialEntries={['/workouts?session_id=50']}><CapabilityProvider><WorkoutLogPage /></CapabilityProvider></MemoryRouter>)

    expect(await screen.findByRole('dialog', { name: 'Track Repeats' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByText('TB2 Session')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Sport')).not.toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('Run type'), 'EASY')
    expect(screen.getByText('Recovery Jog')).toBeInTheDocument()
    expect(screen.queryByText('Track Repeats')).not.toBeInTheDocument()
    await user.type(screen.getByLabelText('From'), '2026-08-24')
    expect(screen.getByText('No matching runs')).toBeInTheDocument()
  })

  it('requires irreversible confirmation before deleting a run', async () => {
    const session = { id: 7, date: '2026-08-23', workout_kind: 'RUNNING', session_type: 'Easy', duration_minutes: 45, rpe: 3, srpe_load: 135 }
    const mock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => new Response(JSON.stringify(init?.method === 'DELETE' ? { deleted: true, id: 7 } : { items: [session] }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', mock)
    const user = userEvent.setup()
    render(<MemoryRouter><CapabilityProvider><WorkoutLogPage /></CapabilityProvider></MemoryRouter>)

    await user.click(await screen.findByRole('button', { name: 'View Easy' }))
    await user.click(screen.getByRole('button', { name: 'Delete run' }))
    expect(mock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false)
    expect(screen.getByText(/cannot be undone/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Delete permanently' }))
    await waitFor(() => expect(mock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(true))
  })

  it('syncs one run with its Garmin FIT file and exports it for ChatGPT', async () => {
    const session = { id: 18, date: '2026-11-19', workout_kind: 'RUNNING', session_type: 'EASY', title: 'Old run', duration_minutes: 54, distance_km: 10, rpe: 3, splits: [], interval_blocks: [], climbing_attempts: [], strength_sets: [], subjective_feedback_source: 'NONE' }
    const calls: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      calls.push(`${init?.method ?? 'GET'} ${new URL(url, window.location.href).pathname}`)
      if (url.includes('/handoff/session/18')) return new Response('# GARMIN_TRAINING_HANDOFF_V3\n- REPORT_MODE: SESSION', { status: 200 })
      const body = url.includes('/capabilities') ? capabilitiesOff
        : url.includes('/completed-sessions/18/garmin-sync') ? { session, garmin_activity_id: '25129193549', laps: 11, strides: 4, errors: [] }
          : url.includes('/runs/inbox') ? { items: [], total: 0 } : { items: [session], total: 1 }
      return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }))
    const user = userEvent.setup()
    render(<MemoryRouter><CapabilityProvider><WorkoutLogPage /></CapabilityProvider></MemoryRouter>)
    await user.click(await screen.findByRole('button', { name: 'View Old run' }))
    await user.click(screen.getByRole('button', { name: 'Sync with Garmin FIT' }))
    expect(await screen.findByText('Synced Garmin activity #25129193549: 11 laps, 4 strides.')).toBeInTheDocument()
    expect(calls).toContain('POST /api/v1/completed-sessions/18/garmin-sync')
    await user.click(screen.getByRole('button', { name: 'Export for ChatGPT' }))
    const exportDialog = within(screen.getByRole('dialog', { name: 'Export this run for ChatGPT' }))
    expect(await exportDialog.findByLabelText('Export preview')).toHaveValue('# GARMIN_TRAINING_HANDOFF_V3\n- REPORT_MODE: SESSION')
  })

  it('edits an older recorded run and keeps its recorded laps unchanged', async () => {
    const session = {
      id: 18, date: '2026-08-23', start_time: '07:30', workout_kind: 'RUNNING', session_type: 'EASY', title: 'Morning Run', duration_minutes: 45, distance_km: 8, rpe: 4,
      average_pace_seconds_per_km: 330, average_hr: 150, cadence: 176,
      splits: [{ lap_index: 1, distance_km: 1, elapsed_time_seconds: 330, average_hr: 148, cadence: 174 }],
      interval_blocks: [], climbing_attempts: [], strength_sets: [], subjective_feedback_source: 'NONE',
    }
    const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const body = url.includes('/capabilities') ? capabilitiesOff
        : url.includes('/completed-sessions/18') && init?.method === 'PATCH' ? { ...session, title: 'Corrected Run' }
          : url.includes('/integrations/garmin/runs/inbox') || url.includes('/planned-sessions') ? { items: [], total: 0 }
            : { items: [session], total: 1 }
      return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
    })
    vi.stubGlobal('fetch', mock)
    const user = userEvent.setup()
    render(<MemoryRouter><CapabilityProvider><WorkoutLogPage /></CapabilityProvider></MemoryRouter>)

    await user.click(await screen.findByRole('button', { name: 'View Morning Run' }))
    await user.click(screen.getByRole('button', { name: 'Edit run' }))
    expect(screen.getByLabelText('Title')).toHaveValue('Morning Run')
    expect(screen.getByLabelText(/^Duration/)).toHaveValue('45:00')
    await user.clear(screen.getByLabelText('Title'))
    await user.type(screen.getByLabelText('Title'), 'Corrected Run')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => expect(mock.mock.calls.some(([input, init]) => String(input).includes('/completed-sessions/18') && init?.method === 'PATCH')).toBe(true))
    const patchCall = mock.mock.calls.find(([input, init]) => String(input).includes('/completed-sessions/18') && init?.method === 'PATCH')
    expect(JSON.parse(String(patchCall?.[1]?.body))).toMatchObject({ title: 'Corrected Run', duration_minutes: 45, splits: [{ lap_index: 1, distance_km: 1, elapsed_time_seconds: 330, average_hr: 148, cadence: 174 }] })
  })

  it('labels a fast start as startup acceleration and lets the athlete confirm no strides', async () => {
    const fast = (stride: number, start: number, classification: 'STRIDE' | 'STARTUP_ACCELERATION', reasons: string[]) => ({ stride, start_km: start / 300, start_timer_seconds: start, fast_seconds: 14, best_6s_pace_seconds_per_km: 190, recovery_seconds: 94, recovery_until: classification === 'STRIDE' ? 'NEXT' : 'NONE', jog_seconds: 80, jog_pace_seconds_per_km: 360, max_hr_within_15s: 150, classification, classification_confidence: 'HIGH', classification_reasons: reasons, classification_evidence: { start_seconds: start, fast_seconds: 14, peak_speed_ratio: 1.7, peak_power_ratio: 1.02, exit_speed_ratio: 1.0, set_size: 1 } })
    const rows = [fast(1, 8, 'STARTUP_ACCELERATION', ['STARTS_IN_FIRST_60S', 'ISOLATED', 'SETTLES_TO_STEADY_PACE', 'NO_MATCHING_POWER_SURGE']), fast(2, 2800, 'STRIDE', ['PART_OF_SET', 'POWER_SURGE'])]
    const session = { id: 61, date: '2026-11-27', workout_kind: 'RUNNING', session_type: 'EASY', title: 'Morning Run', duration_minutes: 50, distance_km: 10, rpe: 3, objective_source: 'GARMIN', garmin_activity_id: '1', garmin_record_id: 9, garmin_laps: [], garmin_laps_meta: { analysis: { samples: 3000, halves: [], strides: rows, stride_baseline_pace_seconds_per_km: 330 } }, stride_check: null, stride_summary: { athlete_check: null, analysed: true, strides: 1, startup_accelerations: 1, overridden_by_athlete: 0, rows: rows.map((row) => ({ ...row, effective_classification: row.classification, classification_source: 'DETECTED' })) }, splits: [], interval_blocks: [], climbing_attempts: [], strength_sets: [], subjective_feedback_source: 'NONE' }
    const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const body = url.includes('/capabilities') ? capabilitiesOff
        : url.includes('/runs/9/review') && init?.method === 'POST' ? { ...session, stride_check: 'NONE' }
          : url.includes('/runs/inbox') ? { items: [], total: 0 }
            : url.includes('/streams') || url.includes('/similar') ? {}
              : { items: [session], total: 1 }
      return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
    })
    vi.stubGlobal('fetch', mock)
    const user = userEvent.setup()
    render(<MemoryRouter><CapabilityProvider><WorkoutLogPage /></CapabilityProvider></MemoryRouter>)
    expect(await screen.findByText('10.00 km · 1 strides')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'View Morning Run' }))
    const dialog = within(screen.getByRole('dialog'))
    expect(dialog.getByText('Strides · 1 (1 startup acceleration)')).toBeInTheDocument()
    expect(dialog.getByText('Startup acceleration')).toBeInTheDocument()
    expect(dialog.getByText('starts in first 60 s, isolated, settles straight into steady pace, no matching power surge')).toBeInTheDocument()
    await user.selectOptions(dialog.getByLabelText('Strides in this run'), 'NONE')
    await waitFor(() => expect(mock.mock.calls.some(([input]) => String(input).includes('/runs/9/review'))).toBe(true))
    const post = mock.mock.calls.find(([input]) => String(input).includes('/runs/9/review'))
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ stride_check: 'NONE' })
  })
})