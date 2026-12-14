import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { localIsoDate } from '../lib/format'
import type { CalendarRange, RunTotals, TrainingTrend } from '../types'
import { CalendarPage } from './CalendarPage'

afterEach(() => { vi.unstubAllGlobals() })

function shift(day: string, days: number): string {
  const [y = 2000, m = 1, d = 1] = day.split('-').map(Number)
  const date = new Date(y, m - 1, d + days)
  return localIsoDate(date)
}

const totals = (km: number, runs: number, extra: Partial<RunTotals> = {}): RunTotals => ({ start: '', end: '', days: 7, runs, km, seconds: km * 300, elevation_m: km * 4, average_pace_seconds_per_km: runs ? 300 : null, longest_km: runs ? km : null, km_per_week: km, quality_runs: 0, long_runs: 0, ...extra })

function setup() {
  const today = localIsoDate()
  const run = { id: 77, date: today, start_time: '07:15', duration_minutes: 52, session_type: 'EASY', title: 'Morning Run', distance_km: 10.4, average_pace_seconds_per_km: 300, average_hr: 148, elevation_m: 40, rpe: null, garmin: true, laps: 11, strides: 5 }
  const calendar = (url: URL): CalendarRange => ({ start: url.searchParams.get('start')!, end: url.searchParams.get('end')!, days: { [today]: { km: 10.4, seconds: 3120, runs: [run] } }, totals: totals(10.4, 1), previous: totals(8, 1) })
  const trend = (range: string): TrainingTrend => {
    const count = range === '1y' ? 52 : 30
    const step = range === '1y' ? 7 : 1
    const series = Array.from({ length: count }, (_, index) => {
      const end = shift(today, -(count - 1 - index) * step)
      return { start: shift(end, -(step - 1)), end, km: index % 3 ? 8 : 0, seconds: index % 3 ? 2400 : 0, elevation_m: 20, runs: index % 3 ? 1 : 0, rolling_km: 40, rolling_seconds: 12000, rolling_elevation_m: 100, rolling_runs: 5 }
    })
    return { range: range as TrainingTrend['range'], bucket_days: step, rolling_label: step === 1 ? 'Rolling 7-day total' : 'Rolling 4-week average', series, current: totals(160, 20, { days: count * step }), previous: totals(120, 16) }
  }
  const recovery = { start: shift(today, -29), end: today, days: [], summary: { resting_hr: { latest: null, latest_date: null, average: null, min: null, max: null }, hrv_last_night: { latest: null, latest_date: null, average: null, min: null, max: null }, sleep_seconds: { latest: null, latest_date: null, average: null, min: null, max: null }, sleep_score: { latest: null, latest_date: null, average: null, min: null, max: null } } }
  const zoneList = [
    { zone: 1, label: 'Recovery / easy', min_bpm: null, max_bpm: 149 },
    { zone: 2, label: 'Aerobic', min_bpm: 150, max_bpm: 157 },
    { zone: 3, label: 'Tempo', min_bpm: 158, max_bpm: 166 },
    { zone: 4, label: 'Sub-threshold', min_bpm: 167, max_bpm: 175 },
    { zone: 5, label: 'Threshold and above', min_bpm: 176, max_bpm: null },
  ]
  const zones = (weeks: number) => ({
    end: today, weeks, runs: weeks * 4, runs_with_hr: weeks * 4 - 1,
    settings: { model: 'FRIEL_LTHR_RUN', lactate_threshold_hr: 176, lactate_threshold_source: 'GARMIN_WATCH', max_hr: 197, max_hr_source: 'GARMIN_WATCH', athlete_lactate_threshold_hr: null, athlete_max_hr: null, watch: null, zones: zoneList },
    buckets: Array.from({ length: weeks }, (_, index) => ({ start: shift(today, -7 * (weeks - index) + 1), end: shift(today, -7 * (weeks - index - 1)), runs: 4, runs_with_hr: index === weeks - 1 ? 3 : 4, zone_seconds: [3600, 7200, 1800, 600, 300] })),
    total_zone_seconds: [3600 * weeks, 7200 * weeks, 1800 * weeks, 600 * weeks, 300 * weeks],
  })
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input), 'http://local')
    const body = url.pathname.endsWith('/review/calendar') ? calendar(url) : url.pathname.endsWith('/review/trend') ? trend(url.searchParams.get('range') ?? '1m') : url.pathname.endsWith('/review/zones') ? zones(Number(url.searchParams.get('weeks'))) : recovery
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fetchMock)
  return { today, fetchMock }
}

const calls = (fetchMock: ReturnType<typeof vi.fn>, path: string) => fetchMock.mock.calls.map(([input]) => new URL(String(input), 'http://local')).filter((url) => url.pathname.endsWith(path))

it('shows this week as a time grid with an overview against last week', async () => {
  const { today, fetchMock } = setup()
  render(<MemoryRouter><CalendarPage /></MemoryRouter>)

  const week = await screen.findByRole('grid', { name: 'Runs this week' })
  expect(within(week).getByRole('button', { name: /10\.4 km/ })).toHaveTextContent('07:15 · Easy')
  expect(within(week).getByText('5:00 /km · 5 strides')).toBeInTheDocument()
  const first = calls(fetchMock, '/review/calendar')[0]!
  const start = first.searchParams.get('start')!
  expect(new Date(`${start}T00:00:00`).getDay()).toBe(1)
  expect(first.searchParams.get('end')).toBe(today) // the current week is requested up to today so the comparison is like-for-like
  expect(start <= today && today <= shift(start, 6)).toBe(true)
  expect(screen.getAllByText(/^\+30% vs (same days )?last week$/).length).toBeGreaterThan(0)
  expect(screen.getByText(/^±0% vs (same days )?last week$/)).toBeInTheDocument()
})

it('switches to a month view with weekly totals', async () => {
  const { today, fetchMock } = setup()
  const user = userEvent.setup()
  render(<MemoryRouter><CalendarPage /></MemoryRouter>)
  await screen.findByRole('grid', { name: 'Runs this week' })

  await user.click(screen.getByRole('tab', { name: 'Month' }))
  const month = await screen.findByRole('grid', { name: 'Runs this month' })
  const last = calls(fetchMock, '/review/calendar').at(-1)!
  expect(last.searchParams.get('start')).toBe(`${today.slice(0, 7)}-01`)
  expect(within(month).getAllByText('10.4 km').length).toBeGreaterThanOrEqual(2)

  await user.click(screen.getByRole('button', { name: 'Previous month' }))
  await screen.findByRole('grid', { name: 'Runs this month' })
  expect(calls(fetchMock, '/review/calendar').at(-1)!.searchParams.get('start')).not.toBe(`${today.slice(0, 7)}-01`)
})

it('draws a rolling trend and changes window without calendar months', async () => {
  const { today, fetchMock } = setup()
  const user = userEvent.setup()
  render(<MemoryRouter><CalendarPage /></MemoryRouter>)

  expect(await screen.findByRole('img', { name: 'Distance trend' })).toBeInTheDocument()
  expect(calls(fetchMock, '/review/trend')[0]!.searchParams.get('range')).toBe('1m')
  expect(calls(fetchMock, '/review/trend')[0]!.searchParams.get('end')).toBe(today)
  expect(screen.getByText('Last 30 days')).toBeInTheDocument()
  expect(screen.getByText(/Rolling 7-day total: 40\.0 km/)).toBeInTheDocument()

  await user.click(within(screen.getByRole('tablist', { name: 'Trend range' })).getByRole('tab', { name: '1Y' }))
  expect(await screen.findByText('Last 12 months')).toBeInTheDocument()
  expect(calls(fetchMock, '/review/trend').at(-1)!.searchParams.get('range')).toBe('1y')
  expect((await screen.findAllByText(/Rolling 4-week average/)).length).toBeGreaterThan(0)

  await user.click(screen.getByRole('tab', { name: 'Time' }))
  expect(await screen.findByRole('img', { name: 'Time trend' })).toBeInTheDocument()
  expect(screen.getByText('No recovery data yet')).toBeInTheDocument()
})

it('shows time in heart-rate zones per rolling 7 days from the LTHR zones', async () => {
  const { fetchMock } = setup()
  const user = userEvent.setup()
  render(<MemoryRouter><CalendarPage /></MemoryRouter>)

  expect(await screen.findByRole('img', { name: 'Time in heart-rate zones per 7 days' })).toBeInTheDocument()
  expect(calls(fetchMock, '/review/zones')[0]!.searchParams.get('weeks')).toBe('12')
  expect(screen.getByText(/Zones from LTHR/)).toHaveTextContent("Zones from LTHR 176 bpm (your watch's value)")
  expect(screen.getByText('47 of 48 runs have heart-rate data; the rest need their FIT file (Data Sources).')).toBeInTheDocument()
  expect(screen.getAllByText('150–157').length).toBeGreaterThan(0)
  await user.click(within(screen.getByRole('tablist', { name: 'Zone range' })).getByRole('tab', { name: '4W' }))
  await screen.findByText('15 of 16 runs have heart-rate data; the rest need their FIT file (Data Sources).')
  expect(calls(fetchMock, '/review/zones').at(-1)!.searchParams.get('weeks')).toBe('4')
})
