import type { ApiCapabilities, RecoverySnapshot, TodayDashboard } from '../types'
import { vi } from 'vitest'

export const capabilitiesOff: ApiCapabilities = {
  ai_configured: false,
  image_extraction: false,
  text_extraction: false,
  transcription: false,
  ai_session_analysis: false,
  ai_adaptation: false,
  ai_weekly_review: false,
  ai_planner: false,
  reason: 'No OpenAI API key is configured.',
}

export function emptyRecovery(date = '2026-08-23'): RecoverySnapshot {
  return {
    date,
    night_of: date,
    available: false,
    synced_at: null,
    sleep: { start_local: null, end_local: null, total_seconds: null, deep_seconds: null, light_seconds: null, rem_seconds: null, awake_seconds: null, score: null, score_qualifier: null, feedback: null, need_minutes: null, average_hr: null, average_respiration: null, average_spo2: null, lowest_spo2: null, average_stress: null, awake_count: null },
    hrv: { last_night_average: null, last_night_5min_high: null, weekly_average: null, baseline_low: null, baseline_high: null, status: null },
    resting_hr: null,
    body_battery: { sleep_charge: null, max: null, min: null },
    previous_7_days: { days_with_data: 0, resting_hr_average: null, sleep_seconds_average: null, sleep_score_average: null, hrv_last_night_average: null },
  }
}

export const todayFixture: TodayDashboard = {
  date: '2026-08-23',
  sessions: [],
  unlinked_garmin_runs: [],
  recovery: emptyRecovery(),
  garmin: { available: true, last_sync: null },
}

export function installFetchMock(): ReturnType<typeof vi.fn> {
  const mock = vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    let body: unknown = { items: [] }
    if (url.includes('/capabilities')) body = capabilitiesOff
    else if (url.includes('/today')) body = todayFixture
    else if (url.includes('/settings')) body = {
      gym_name: 'Home Gym', grade_display: 'BOTH', retain_screenshots: false, retain_audio: false,
      engine: { base_stress_divisor: 90, base_stress_cap: 10, hard_attempt_threshold: 10, hard_attempt_increment: 0.015, hard_attempt_cap: 1.25, readiness_good_threshold: 7.5, readiness_moderate_threshold: 5, half_lives: { CARDIOVASCULAR: 18, LOWER_BODY: 30, FINGER_FOREARM: 36, PULLING_UPPER_BODY: 30, NEURAL: 24, SYSTEMIC: 18 } },
    }
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', mock)
  return mock
}
