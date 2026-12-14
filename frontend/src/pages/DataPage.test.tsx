import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { DataPage } from './DataPage'

afterEach(() => vi.unstubAllGlobals())

it('distinguishes retained readings and missing fields, and sends the chosen sync range', async () => {
  const status = { available: true, today: '2026-11-15', timezone: 'Europe/London', activity_count: 12, daily_count: 25, first_activity_date: '2026-10-15', last_activity_date: '2026-11-14', runs: [], days: [{ date: '2026-11-14', sleep_seconds: 28800, sleep_score: 90, resting_hr: 52, hrv_last_night: null, stress_average: null, body_battery_min: null, body_battery_max: null, steps: 12000, sections: { sleep: { status: 'AVAILABLE', missing_fields: ['sleep_seconds'] }, summary: { status: 'AVAILABLE' }, hrv: { status: 'MISSING' } } }] }
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => new Response(JSON.stringify(String(input).endsWith('/sync') && init?.method === 'POST' ? { status: 'PARTIAL', counts: { activities: 12, days: 25, days_missing: 3 }, errors: ['Sleep unavailable'] } : status), { status: 200 }))
  vi.stubGlobal('fetch', mock)
  const user = userEvent.setup()
  render(<DataPage />)
  expect(await screen.findByText('8.0 *')).toBeInTheDocument()
  expect(screen.getByText('90')).toBeInTheDocument()
  await user.type(screen.getByLabelText('From · optional'), '2026-11-01')
  await user.type(screen.getByLabelText('To · optional'), '2026-11-14')
  await user.click(screen.getByRole('button', { name: 'Sync Garmin' }))
  const notice = await screen.findByText(/Sleep unavailable/)
  expect(notice.closest('.inline-notice')).toHaveClass('notice-warning')
  await waitFor(() => expect(mock.mock.calls.some(([input]) => String(input).endsWith('/sync'))).toBe(true))
  const post = mock.mock.calls.find(([input]) => String(input).endsWith('/sync'))
  expect(JSON.parse(String(post?.[1]?.body))).toEqual({ start: '2026-11-01', end: '2026-11-14' })
})
