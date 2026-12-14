import type {
  StrideCheck,
  FitBackfillResult,
  FitBackfillStatus,
  PersonalRecords,
  RunStreams,
  SimilarRuns,
  WeeklyZones,
  ZoneSettings,
  AdaptationProposal,
  ApiCapabilities,
  AppSettings,
  ApiList,
  AthleteProfile,
  ClimbingState,
  CompletedSession,
  FatigueValue,
  Goal,
  GarminActivity,
  GarminDataStatus,
  GarminSyncRun,
  ReviewPlanProposal,
  ReadinessSummary,
  RecoveryCheckIn,
  RunningState,
  TodayDashboard,
  SessionGarminSync,
  CalendarRange,
  TrainingTrend,
  TrendRange,
  RecoveryTrend,
  NightDetail,
  WeeklyReview,
  WorkoutExtraction,
} from '../types'

// Production is always served by FastAPI as a one-origin app (including Tailscale phone access).
// Only Vite development may point directly at the local backend.
const API_BASE = (import.meta.env.PROD ? '/api/v1' : import.meta.env.VITE_API_BASE_URL ?? '/api/v1').replace(/\/$/, '')
const DEFAULT_REQUEST_TIMEOUT_MS = 20_000
const EXTERNAL_SYNC_REQUEST_TIMEOUT_MS = 600_000
const WORKOUT_EXTRACTION_REQUEST_TIMEOUT_MS = 70_000
const TRANSCRIPTION_REQUEST_TIMEOUT_MS = 120_000
const AI_PLANNING_REQUEST_TIMEOUT_MS = 130_000

function audioUploadFilename(file: Blob, stem: string): string {
  const mediaType = (file.type.split(';', 1)[0] ?? '').toLowerCase()
  const extensions: Record<string, string> = {
    'audio/mp4': 'm4a',
    'audio/m4a': 'm4a',
    'audio/x-m4a': 'm4a',
    'audio/mpeg': 'mp3',
    'audio/mp3': 'mp3',
    'audio/ogg': 'ogg',
    'audio/wav': 'wav',
    'audio/x-wav': 'wav',
    'audio/flac': 'flac',
    'audio/webm': 'webm',
  }
  const extension = extensions[mediaType] ?? 'webm'
  return `${stem}.${extension}`
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly fieldErrors?: Record<string, string[]>
  readonly retryable: boolean
  readonly requestId?: string

  constructor(message: string, status = 0, details?: Record<string, unknown>) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = typeof details?.code === 'string' ? details.code : status === 0 ? 'NETWORK_ERROR' : 'API_ERROR'
    this.fieldErrors = details?.field_errors as Record<string, string[]> | undefined
    this.retryable = details?.retryable === true || status === 0 || status >= 500
    this.requestId = typeof details?.request_id === 'string' ? details.request_id : undefined
  }
}

async function request<T>(path: string, init: RequestInit = {}, timeoutMs = DEFAULT_REQUEST_TIMEOUT_MS): Promise<T> {
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), timeoutMs)
  try {
    const isForm = init.body instanceof FormData
    const response = await fetch(`${API_BASE}${path}`, {
      ...init,
      signal: init.signal ?? controller.signal,
      headers: {
        Accept: 'application/json',
        ...(isForm ? {} : { 'Content-Type': 'application/json' }),
        ...init.headers,
      },
    })
    if (!response.ok) {
      let details: Record<string, unknown> = {}
      try {
        details = (await response.json()) as Record<string, unknown>
      } catch {
        details = {}
      }
      const validationDetail = Array.isArray(details.detail)
        ? details.detail.map((item) => {
          if (!item || typeof item !== 'object') return null
          const row = item as { loc?: unknown; msg?: unknown }
          const location = Array.isArray(row.loc) ? row.loc.filter((part) => part !== 'body').join('.') : ''
          const message = typeof row.msg === 'string' ? row.msg.replace(/^Value error,\s*/i, '') : ''
          return message ? `${location ? `${location}: ` : ''}${message}` : null
        }).filter(Boolean).join('; ')
        : ''
      const message = typeof details.detail === 'string' ? details.detail : validationDetail || (typeof details.message === 'string' ? details.message : `Request failed (${response.status})`)
      throw new ApiError(message, response.status, details)
    }
    if (response.status === 204) return undefined as T
    return (await response.json()) as T
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (error instanceof DOMException && error.name === 'AbortError') throw new ApiError('The request timed out. Your unsaved input is still here.')
    if (error instanceof TypeError) throw new ApiError('Cannot reach the training app. Check that it is running on your Mac, then retry. Your saved data is unchanged.')
    throw new ApiError(error instanceof Error ? error.message : 'Unable to reach the local server.')
  } finally {
    window.clearTimeout(timeout)
  }
}

async function download(path: string): Promise<Blob> {
  const response = await fetch(`${API_BASE}${path}`, { headers: { Accept: 'application/octet-stream' } })
  if (!response.ok) throw new ApiError(`Download failed (${response.status})`, response.status)
  return response.blob()
}

async function requestText(path: string): Promise<string> {
  const response = await fetch(`${API_BASE}${path}`, { headers: { Accept: 'text/plain' } })
  if (!response.ok) throw new ApiError(`Request failed (${response.status})`, response.status)
  return response.text()
}

const json = (body: unknown): string => JSON.stringify(body)

export const api = {
  capabilities: () => request<ApiCapabilities>('/capabilities'),
  dailyHandoff: (date: string) => requestText(`/handoff/daily?date=${encodeURIComponent(date)}`),
  sessionHandoff: (id: string | number) => requestText(`/handoff/session/${encodeURIComponent(String(id))}`),
  syncSessionWithGarmin: (id: string | number) => request<SessionGarminSync>(`/completed-sessions/${encodeURIComponent(String(id))}/garmin-sync`, { method: 'POST', body: '{}' }, EXTERNAL_SYNC_REQUEST_TIMEOUT_MS),
  reviewCalendar: (start: string, end: string) => request<CalendarRange>(`/review/calendar?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`),
  reviewTrend: (range: TrendRange, end: string) => request<TrainingTrend>(`/review/trend?range=${range}&end=${encodeURIComponent(end)}`),
  reviewZones: (weeks: number, end: string) => request<WeeklyZones>(`/review/zones?weeks=${weeks}&end=${encodeURIComponent(end)}`),
  reviewRecords: (end: string) => request<PersonalRecords>(`/review/records?end=${encodeURIComponent(end)}`),
  zoneSettings: () => request<ZoneSettings>('/settings/heart-rate-zones'),
  saveZoneSettings: (values: { lactate_threshold_hr: number | null; max_hr: number | null }) => request<ZoneSettings>('/settings/heart-rate-zones', { method: 'PUT', body: JSON.stringify(values) }),
  runStreams: (id: number) => request<RunStreams>(`/completed-sessions/${id}/streams`),
  similarRuns: (id: number, withId?: number) => request<SimilarRuns>(`/completed-sessions/${id}/similar${withId ? `?with=${withId}` : ''}`),
  fitBackfillStatus: () => request<FitBackfillStatus>('/integrations/garmin/fit-backfill'),
  fitBackfill: (skip: string[]) => request<FitBackfillResult>('/integrations/garmin/fit-backfill', { method: 'POST', body: JSON.stringify({ limit: 6, skip }) }, EXTERNAL_SYNC_REQUEST_TIMEOUT_MS),
  recoveryTrend: (end: string, days: number) => request<RecoveryTrend>(`/review/recovery?end=${encodeURIComponent(end)}&days=${days}`),
  recoveryNight: (date: string) => request<NightDetail>(`/recovery/night?date=${encodeURIComponent(date)}`),
  today: (date?: string) => request<TodayDashboard>(`/today${date ? `?date=${encodeURIComponent(date)}` : ''}`),
  profile: () => request<AthleteProfile>('/athlete/profile'),
  saveProfile: (body: Partial<AthleteProfile>) => request<AthleteProfile>('/athlete/profile', { method: 'PATCH', body: json(body) }),
  goals: () => request<ApiList<Goal>>('/goals'),
  saveGoal: (body: Partial<Goal>) => request<Goal>('/goals', { method: 'POST', body: json(body) }),
  runningState: () => request<RunningState>('/athlete-state/running'),
  climbingState: () => request<ClimbingState>('/athlete-state/climbing'),
  setRunningPhase: (phase: string) => request<RunningState>('/athlete-state/running/phase', { method: 'PATCH', body: json({ phase }) }),
  setClimbingPhase: (phase: string) => request<ClimbingState>('/athlete-state/climbing/phase', { method: 'PATCH', body: json({ phase }) }),
  garminStatus: () => request<GarminDataStatus>('/integrations/garmin/status'),
  garminRunInbox: () => request<ApiList<GarminActivity>>('/integrations/garmin/runs/inbox'),
  syncGarmin: (range: { start?: string; end?: string } = {}) => request<GarminSyncRun>('/integrations/garmin/sync', { method: 'POST', body: json(range) }, EXTERNAL_SYNC_REQUEST_TIMEOUT_MS),
  reviewGarminRun: (id: number, body: { session_type?: string; rpe?: number | null; completed_session_id?: number; title?: string | null; notes?: string | null; subjective_feedback_text?: string | null; subjective_feedback_source?: 'VOICE' | 'TEXT' | 'NONE'; stride_check?: StrideCheck | null }) => request<CompletedSession>(`/integrations/garmin/runs/${id}/review`, { method: 'POST', body: json(body) }),
  completedSessions: () => request<ApiList<CompletedSession>>('/completed-sessions'),
  createCompletedSession: (body: Record<string, unknown>) => request<Record<string, unknown>>('/completed-sessions', { method: 'POST', body: json(body) }),
  updateCompletedSession: (id: string | number, body: Record<string, unknown>) => request<CompletedSession>(`/completed-sessions/${id}`, { method: 'PATCH', body: json(body) }),
  deleteCompletedSession: (id: string | number) => request<{ deleted: boolean; id: number }>(`/completed-sessions/${id}`, { method: 'DELETE' }),
  fatigue: () => request<ApiList<FatigueValue>>('/load-readiness/fatigue'),
  readiness: () => request<ApiList<ReadinessSummary>>('/load-readiness/readiness'),
  saveRecoveryCheckIn: (body: RecoveryCheckIn) => request<RecoveryCheckIn>('/recovery-checkins', { method: 'POST', body: json(body) }),
  adaptations: () => request<ApiList<AdaptationProposal>>('/adaptations'),
  proposeAdaptation: () => request<ApiList<AdaptationProposal>>('/adaptations/propose', { method: 'POST', body: '{}' }, AI_PLANNING_REQUEST_TIMEOUT_MS),
  decideAdaptation: (id: string | number, decision: 'ACCEPT' | 'REJECT', proposedPlan?: Record<string, unknown> | string) => request<AdaptationProposal>(`/adaptations/${id}/decision`, { method: 'POST', body: json({ decision, proposed_plan: proposedPlan }) }),
  transcribeRunningFeedback: (file: Blob) => {
    const data = new FormData()
    data.append('audio', file, audioUploadFilename(file, 'running-feedback'))
    data.append('retain_raw', 'false')
    return request<{ transcript: string }>('/ai/running-feedback/transcribe', { method: 'POST', body: data }, TRANSCRIPTION_REQUEST_TIMEOUT_MS)
  },
  transcribeWorkoutInput: (file: Blob) => {
    const data = new FormData()
    data.append('audio', file, audioUploadFilename(file, 'workout-input'))
    return request<{ transcript: string }>('/ai/workouts/transcribe', { method: 'POST', body: data }, TRANSCRIPTION_REQUEST_TIMEOUT_MS)
  },
  extractWorkoutText: (text: string) => request<WorkoutExtraction>('/ai/workouts/extract-text', { method: 'POST', body: json({ text }) }, WORKOUT_EXTRACTION_REQUEST_TIMEOUT_MS),
  extractWorkoutImage: (file: File, retain = false) => {
    const data = new FormData()
    data.append('image', file)
    data.append('retain_raw', String(retain))
    return request<WorkoutExtraction>('/ai/workouts/extract-image', { method: 'POST', body: data }, TRANSCRIPTION_REQUEST_TIMEOUT_MS)
  },
  weeklyReviews: () => request<ApiList<WeeklyReview>>('/weekly-reviews'),
  generateWeeklyReview: (weekStart: string) => request<WeeklyReview>('/weekly-reviews/generate', { method: 'POST', body: json({ week_start: weekStart }) }, AI_PLANNING_REQUEST_TIMEOUT_MS),
  reviewPlanProposals: (cadence?: 'WEEKLY' | 'MONTHLY') => request<ApiList<ReviewPlanProposal>>(`/review-plan/proposals${cadence ? `?cadence=${cadence}` : ''}`),
  generateWeeklyPlan: (weekStart: string) => request<ReviewPlanProposal>('/review-plan/weekly/generate', { method: 'POST', body: json({ week_start: weekStart }) }, AI_PLANNING_REQUEST_TIMEOUT_MS),
  generateMonthlyPlan: (monthStart: string) => request<ReviewPlanProposal>('/review-plan/monthly/generate', { method: 'POST', body: json({ month_start: monthStart }) }, AI_PLANNING_REQUEST_TIMEOUT_MS),
  editReviewPlan: (id: string | number, proposedPlan: Record<string, unknown>) => request<ReviewPlanProposal>(`/review-plan/proposals/${id}`, { method: 'PATCH', body: json({ proposed_plan: proposedPlan }) }),
  approveReviewPlan: (id: string | number) => request<ReviewPlanProposal>(`/review-plan/proposals/${id}/approve`, { method: 'POST', body: '{}' }),
  cancelReviewPlan: (id: string | number) => request<ReviewPlanProposal>(`/review-plan/proposals/${id}/cancel`, { method: 'POST', body: '{}' }),
  createBackup: () => download('/data/backup'),
  exportCsv: (entity: string) => download(`/data/export/${encodeURIComponent(entity)}.csv`),
  restoreBackup: (file: File) => {
    const data = new FormData()
    data.append('backup', file)
    return request<{ restored: boolean; records: number }>('/data/restore', { method: 'POST', body: data })
  },
  seedDemo: () => request<{ created: number }>('/demo/seed', { method: 'POST', body: '{}' }),
  removeDemo: () => request<{ removed: number }>('/demo', { method: 'DELETE' }),
  settings: () => request<AppSettings>('/settings'),
  saveSettings: (body: Partial<AppSettings>) => request<AppSettings>('/settings', { method: 'PATCH', body: json(body) }),
}

export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  URL.revokeObjectURL(url)
}
