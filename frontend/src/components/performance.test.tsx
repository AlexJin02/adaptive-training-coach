import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { RecordsPage } from '../pages/RecordsPage'
import type { ComparableRun, HeartRateZone, RunStreams, SimilarRuns } from '../types'
import { FitBackfillCard, HeartRateZoneSettings, RunChartsView, SimilarRunsView, ZoneBar } from './performance'

afterEach(() => { vi.unstubAllGlobals() })

const zones: HeartRateZone[] = [
  { zone: 1, label: 'Recovery / easy', min_bpm: null, max_bpm: 149 },
  { zone: 2, label: 'Aerobic', min_bpm: 150, max_bpm: 157 },
  { zone: 3, label: 'Tempo', min_bpm: 158, max_bpm: 166 },
  { zone: 4, label: 'Sub-threshold', min_bpm: 167, max_bpm: 175 },
  { zone: 5, label: 'Threshold and above', min_bpm: 176, max_bpm: null },
]

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

it('shows each zone with bpm range, time and share', () => {
  render(<ZoneBar zones={zones} seconds={[600, 1800, 600, 0, 0]} />)
  expect(screen.getByRole('img')).toHaveAccessibleName('Zone 1 20%, Zone 2 60%, Zone 3 20%, Zone 4 0%, Zone 5 0%')
  expect(screen.getByText('< 150')).toBeInTheDocument()
  expect(screen.getByText('≥ 176')).toBeInTheDocument()
  expect(screen.getByText('30:00')).toBeInTheDocument()
  expect(screen.getByText('60%')).toBeInTheDocument()
})

it('charts pace, heart rate and elevation by default and adds other FIT metrics on demand', async () => {
  const n = 50
  const data: RunStreams = {
    session_id: 1, points: n, laps: [{ lap: 1, start_km: 0, end_km: 0.5 }, { lap: 2, start_km: 0.5, end_km: 1 }],
    series: {
      t: Array.from({ length: n }, (_, i) => i * 6), d: Array.from({ length: n }, (_, i) => i * 0.02),
      pace: Array.from({ length: n }, () => 300), hr: Array.from({ length: n }, (_, i) => 140 + i / 2),
      elevation: Array.from({ length: n }, () => 12), cadence: Array.from({ length: n }, () => 178), power: Array.from({ length: n }, () => null),
    },
    zones, zone_seconds: [200, 100, 0, 0, 0], lactate_threshold_hr: 176,
  }
  const user = userEvent.setup()
  render(<RunChartsView data={data} />)
  expect(screen.getByRole('img', { name: 'Pace over distance' })).toBeInTheDocument()
  expect(screen.getByRole('img', { name: 'Heart rate over distance' })).toBeInTheDocument()
  expect(screen.getByRole('img', { name: 'Elevation over distance' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Power' })).not.toBeInTheDocument() // no power data
  await user.click(screen.getByRole('button', { name: 'Cadence' }))
  expect(screen.getByRole('img', { name: 'Cadence over distance' })).toBeInTheDocument()
  await user.click(screen.getByRole('tab', { name: 'Time' }))
  expect(screen.getByRole('img', { name: 'Pace over time' })).toBeInTheDocument()
  expect(screen.getByText('Time in heart-rate zones · LTHR 176 bpm')).toBeInTheDocument()
})

const comparable = (overrides: Partial<ComparableRun>): ComparableRun => ({
  session_id: 1, date: '2026-11-23', title: 'Greenwich Running', session_type: 'EASY', distance_km: 8.01, timer_seconds: 2631,
  pace_seconds_per_km: 328.7, grade_adjusted_pace_seconds_per_km: 325.8, average_hr: 148, metres_per_beat: 1.24, decoupling_percent: 3.4,
  cadence_spm: 186, power_w: 311, temperature_c: null, rpe: 2, reps: [], ...overrides,
})

it('compares steady runs with deltas against this run and an efficiency trend', () => {
  const data: SimilarRuns = {
    mode: 'CONTINUOUS', rep_detection: null, rule: "Steady runs of the same run type within ±20% of this run's distance.",
    reference: comparable({}),
    matches: [comparable({ session_id: 2, date: '2026-11-04', pace_seconds_per_km: 325.9, average_hr: 158, metres_per_beat: 1.17 }), comparable({ session_id: 3, date: '2026-10-20', average_hr: 161, metres_per_beat: 1.14 })],
    extra: null, total_matches: 2,
  }
  render(<SimilarRunsView data={data} />)
  const table = within(screen.getAllByRole('table')[0]!)
  expect(table.getByText('This run')).toBeInTheDocument()
  expect(table.getByText('+10')).toHaveClass('chg-down') // 10 bpm higher than this run
  expect(table.getByText('−0.07')).toHaveClass('chg-down') // fewer metres per beat
  expect(screen.getByRole('img', { name: 'Running efficiency across similar runs' })).toBeInTheDocument()
})

it('lines up interval reps side by side', () => {
  const rep = (pace: number, hr: number) => ({ distance_m: 1000, timer_seconds: pace, pace_seconds_per_km: pace, grade_adjusted_pace_seconds_per_km: null, average_hr: hr, max_hr: null, average_power_w: null, average_cadence_spm: null })
  const data: SimilarRuns = {
    mode: 'INTERVALS', rep_detection: 'WORKOUT_STEPS', rule: 'Same number of work reps (2).',
    reference: comparable({ reps: [rep(220, 172), rep(218, 175)] }),
    matches: [comparable({ session_id: 2, date: '2026-11-04', reps: [rep(225, 174), rep(224, 177)] })], extra: null, total_matches: 1,
  }
  render(<SimilarRunsView data={data} />)
  const reps = within(screen.getAllByRole('table')[1]!)
  const headers = reps.getAllByRole('columnheader').map((cell) => cell.textContent)
  expect(headers.slice(0, 2)).toEqual(['Rep', 'This run'])
  expect(headers[2]).toMatch(/Nov 4|4 Nov/)
  expect(reps.getByText('3:40 /km')).toBeInTheDocument()
  expect(reps.getByText('3:45 /km')).toBeInTheDocument()
})

it('lists personal records and expands a distance to its top efforts', async () => {
  const effort = (seconds: number, date: string, id: number) => ({ name: '5K', distance_m: 5000, seconds, pace_seconds_per_km: seconds / 5, start_km: 2, average_hr: 170, session_id: id, date, title: 'Parkrun', session_type: 'RACE' })
  const body = { runs: 80, runs_with_data: 14, distances: [{ name: '5K', distance_m: 5000, all_time: effort(1200, '2026-03-01', 4), last_365_days: effort(1200, '2026-03-01', 4), last_90_days: effort(1290, '2026-11-01', 9), top: [effort(1200, '2026-03-01', 4), effort(1290, '2026-11-01', 9)], efforts: 2, history: [{ date: '2026-03-01', seconds: 1200, session_id: 4 }, { date: '2026-11-01', seconds: 1290, session_id: 9 }] }] }
  vi.stubGlobal('fetch', vi.fn(async () => json(body)))
  const user = userEvent.setup()
  render(<MemoryRouter><RecordsPage /></MemoryRouter>)
  expect(await screen.findByText('Based on 14 of 80 runs. The rest need their FIT file: Data Sources → Download missing FIT files.')).toBeInTheDocument()
  expect(screen.getAllByText('20:00')[0]).toBeInTheDocument()
  expect(screen.getByText('21:30')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: '5K' }))
  expect(screen.getByRole('button', { name: '5K' })).toHaveAttribute('aria-expanded', 'true')
  expect(screen.getByText('Top 2')).toBeInTheDocument()
  expect(screen.getByRole('img', { name: '5K efforts over time' })).toBeInTheDocument()
})

it('downloads missing FIT files in batches until none are left', async () => {
  let missing = 9
  const posts: string[][] = []
  vi.stubGlobal('fetch', vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === 'POST') {
      const body = JSON.parse(String(init.body)) as { skip: string[] }
      posts.push(body.skip)
      const downloaded = posts.length === 1 ? 5 : 3
      missing -= downloaded
      return json({ downloaded, reparsed: 0, failed: posts.length === 1 ? ['77'] : [], errors: [], total: 20, missing, parser_version: 4 })
    }
    return json({ total: 20, missing, parser_version: 4 })
  }))
  const user = userEvent.setup()
  render(<FitBackfillCard available />)
  await user.click(await screen.findByRole('button', { name: 'Download 9 missing FIT files' }))
  expect(await screen.findByText(/Downloaded 8 this time\. 1 could not be read \(activity 77\)/)).toBeInTheDocument()
  expect(posts).toEqual([[], ['77']])
  await waitFor(() => expect(screen.getByText(/of 20 runs have a FIT file/)).toHaveTextContent('19 of 20 runs have a FIT file · 1 missing'))
})

it('saves lactate threshold and clears max HR back to the watch value', async () => {
  const settings = { model: 'FRIEL_LTHR_RUN', lactate_threshold_hr: 176, lactate_threshold_source: 'GARMIN_WATCH', max_hr: 197, max_hr_source: 'GARMIN_WATCH', athlete_lactate_threshold_hr: null, athlete_max_hr: 200, watch: { calc_type: 'percent_max_hr', max_hr: 197, threshold_hr: 176, zone_high_bpm: [], date: '2026-11-26' }, zones }
  const puts: unknown[] = []
  vi.stubGlobal('fetch', vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === 'PUT') puts.push(JSON.parse(String(init.body)))
    return json(settings)
  }))
  const user = userEvent.setup()
  render(<HeartRateZoneSettings />)
  const lthr = await screen.findByLabelText('Lactate threshold HR (bpm)')
  expect(lthr).toHaveAttribute('placeholder', '176 from watch')
  expect(screen.getByText('In use now: LTHR 176 bpm (from your watch).', { exact: false })).toBeInTheDocument()
  await user.type(lthr, '178')
  await user.clear(screen.getByLabelText('Max HR (bpm) · for reference'))
  await user.click(screen.getByRole('button', { name: 'Save heart-rate zones' }))
  await waitFor(() => expect(puts).toEqual([{ lactate_threshold_hr: 178, max_hr: null }]))
})
