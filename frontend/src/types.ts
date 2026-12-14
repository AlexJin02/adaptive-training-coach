export type Sport = 'RUNNING' | 'CLIMBING'
export type RunningSessionType = 'EASY' | 'LONG_RUN' | 'QUALITY' | 'RACE' | 'UNCLASSIFIED'
export type ClimbingSessionType = 'BOULDERING' | 'SPORT_CLIMBING' | 'BOARD'
export type WorkoutKind = Sport | 'STRENGTH' | 'CROSSFIT_CONDITIONING' | 'MOBILITY_RECOVERY'
export type Confidence = 'LOW' | 'MODERATE' | 'HIGH'
export type ReadinessLabel = 'GOOD' | 'MODERATE' | 'LOW'
export type SessionStatus = 'PLANNED' | 'COMPLETED' | 'MODIFIED' | 'SKIPPED' | 'MOVED' | 'REPLACED' | 'REST' | 'CANCELLED'
export type AdaptationAction = 'KEEP' | 'REDUCE_VOLUME' | 'REDUCE_INTENSITY' | 'MOVE' | 'REPLACE' | 'ADD_RECOVERY' | 'PROGRESS'
export type AdaptationSource = 'RULE_ENGINE' | 'AI' | 'MANUAL'
export type GoalType = 'RUNNING_MILEAGE' | 'HALF_MARATHON' | 'MARATHON' | 'BOULDERING' | 'LEAD_CLIMBING'
export type RunningPhase = 'AEROBIC_BASE' | 'VOLUME_BUILD' | 'THRESHOLD_BUILD' | 'HALF_MARATHON_SPECIFIC' | 'MARATHON_SPECIFIC' | 'TAPER' | 'RECOVERY_TRANSITION'
export type ClimbingPhase = 'TECHNIQUE_VOLUME' | 'LIMIT_BOULDERING' | 'MAX_STRENGTH' | 'POWER' | 'POWER_ENDURANCE' | 'LEAD_SPECIFIC' | 'PERFORMANCE' | 'RECOVERY'
export type FatigueDomain = 'CARDIOVASCULAR' | 'LOWER_BODY' | 'FINGER_FOREARM' | 'PULLING_UPPER_BODY' | 'NEURAL' | 'SYSTEMIC'

export interface ApiCapabilities {
  ai_configured: boolean
  image_extraction: boolean
  text_extraction: boolean
  transcription: boolean
  ai_session_analysis: boolean
  ai_adaptation: boolean
  ai_weekly_review: boolean
  ai_planner: boolean
  model?: string | null
  planner_model?: string | null
  vision_model?: string | null
  transcription_model?: string | null
  garmin_sync_available?: boolean
  reason?: string | null
}

export interface Goal {
  id: number | string
  goal_type: GoalType
  description: string
  target_value?: string | null
  target_date?: string | null
  current_status?: string | null
  notes?: string | null
  is_current?: boolean
}

export interface AthleteProfile {
  id?: number | string
  display_name: string
  timezone: string
  current_half_marathon_seconds?: number | null
  current_monthly_km?: number | null
  long_term_monthly_km?: number | null
  stable_weekly_min_km?: number | null
  stable_weekly_max_km?: number | null
  half_marathon_primary_goal_seconds?: number | null
  half_marathon_stretch_goal_seconds?: number | null
  marathon_goal_seconds?: number | null
  tb2_verified_grade?: string | null
  tb2_estimated_grade?: string | null
  top_rope_grade?: string | null
  tb2_long_term_goal?: string | null
  outdoor_boulder_goal?: string | null
  /** Legacy API alias for tb2_long_term_goal. */
  bouldering_goal?: string | null
  route_goal?: string | null
  running_phase: RunningPhase
  climbing_phase: ClimbingPhase
}

export interface CompletedSession {
  stride_check?: StrideCheck | null
  stride_summary?: StrideSummary
  objective_source?: "GARMIN" | "RECORDED"
  garmin_activity_id?: string | null
  garmin_record_id?: number | null
  garmin_synced_at?: string | null
  garmin_metrics?: Record<string, number | string | null> | null
  garmin_title?: string | null
  garmin_timer_seconds?: number | null
  garmin_elapsed_seconds?: number | null
  garmin_moving_seconds?: number | null
  garmin_start_time_local?: string | null
  garmin_laps?: GarminLap[]
  garmin_laps_meta?: GarminLapsMeta
  lap_source?: "PREVIOUSLY_RECORDED" | null
  id: number | string
  date: string
  start_time?: string | null
  workout_kind: WorkoutKind
  session_type: string
  title?: string | null
  duration_minutes: number
  distance_km?: number | null
  rpe?: number | null
  srpe_load?: number | null
  average_pace_seconds_per_km?: number | null
  average_hr?: number | null
  max_hr?: number | null
  elevation_m?: number | null
  cadence?: number | null
  power_w?: number | null
  gym_or_crag?: string | null
  board_name?: string | null
  angle?: number | null
  hard_attempts?: number | null
  max_attempted?: string | null
  max_sent?: string | null
  workout_name?: string | null
  rounds?: number | null
  result_time_seconds?: number | null
  splits?: Array<Record<string, unknown>>
  interval_blocks?: Array<Record<string, unknown>>
  climbing_attempts?: Array<Record<string, unknown>>
  strength_sets?: Array<Record<string, unknown>>
  strength?: {
    workout_name?: string | null
    rounds?: number | null
    result_time_seconds?: number | null
    sets?: Array<Record<string, unknown>>
  } | null
  notes?: string | null
  planned_session_id?: number | string | null
  ai_analysis?: Record<string, unknown> | null
  subjective_feedback_text?: string | null
  subjective_feedback_source?: 'VOICE' | 'TEXT' | 'NONE'
  subjective_feedback_created_at?: string | null
  is_demo?: boolean
}

export interface MonthlyWeekTarget {
  week: number
  distance_km: number
}

export interface MonthlySessionStructureItem {
  session_type: string
  sessions_per_week: number
}

export interface ReadinessComponent {
  domain: FatigueDomain | 'LOCAL_SORENESS'
  value: number
  label: ReadinessLabel
}

export interface ReadinessSummary {
  sport: Sport
  value?: number | null
  label: ReadinessLabel
  components: ReadinessComponent[]
  updated_at?: string | null
  explanation?: string | null
  subjective_delta?: number | null
  local_soreness_penalty?: number | null
  warnings?: string[]
}

export interface FatigueValue {
  domain: FatigueDomain
  latent_value: number
  display_value: number
  display_label?: string | null
  is_high?: boolean
  half_life_hours?: number | null
  updated_at?: string | null
}

export interface AdaptationProposal {
  id: number | string
  session_id: number | string
  session_title: string
  action: AdaptationAction
  original_plan: Record<string, unknown> | string
  proposed_plan: Record<string, unknown> | string
  reason: string
  evidence: string[]
  confidence: Confidence
  source: AdaptationSource
  status?: 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'EDITED'
  created_at?: string
}

export interface GarminLap {
  lap: number
  start_time_utc: string | null
  timer_seconds: number | null
  elapsed_seconds: number | null
  cumulative_timer_seconds: number | null
  distance_m: number | null
  average_pace_seconds_per_km: number | null
  grade_adjusted_pace_seconds_per_km: number | null
  average_hr: number | null
  max_hr: number | null
  average_power_w: number | null
  max_power_w: number | null
  average_cadence_spm: number | null
  average_ground_contact_time_ms: number | null
  average_stride_length_m: number | null
  average_vertical_oscillation_cm: number | null
  average_vertical_ratio_percent: number | null
  total_ascent_m: number | null
  total_descent_m: number | null
  intensity: string | null
  lap_trigger: string | null
  workout_step_index: number | null
}

export interface FitHalf {
  half: 'FIRST' | 'SECOND'
  distance_m: number
  timer_seconds: number
  pace_seconds_per_km: number | null
  average_hr: number | null
  average_power_w: number | null
}

export interface FitStride {
  stride: number
  start_km: number
  start_timer_seconds: number
  fast_seconds: number
  best_6s_pace_seconds_per_km: number
  recovery_seconds: number
  recovery_until: 'NEXT' | 'END' | 'NONE'
  jog_seconds: number
  jog_pace_seconds_per_km: number | null
  max_hr_within_15s: number | null
  classification?: 'STRIDE' | 'STARTUP_ACCELERATION'
  classification_confidence?: 'HIGH' | 'MEDIUM'
  classification_reasons?: string[]
  classification_evidence?: { start_seconds: number; fast_seconds: number; peak_speed_ratio: number; peak_power_ratio: number | null; exit_speed_ratio: number | null; set_size: number }
}

export type StrideCheck = 'NONE' | 'PRESENT'

export interface EffectiveStride extends FitStride {
  effective_classification: 'STRIDE' | 'STARTUP_ACCELERATION' | 'NOT_STRIDE'
  classification_source: 'DETECTED' | 'ATHLETE'
}

export interface StrideSummary {
  athlete_check: StrideCheck | null
  analysed: boolean
  strides: number
  startup_accelerations: number
  overridden_by_athlete: number
  rows: EffectiveStride[]
}

export interface FitAnalysis {
  samples: number
  halves: FitHalf[]
  strides: FitStride[]
  stride_baseline_pace_seconds_per_km: number | null
  device?: string | null
}

export interface GarminLapsMeta {
  parser_version?: number
  gap_method?: string | null
  fit_sha256?: string
  sport?: string | null
  analysis?: FitAnalysis
}

export interface TodaySession extends CompletedSession {
  garmin_review?: GarminActivity | null
}

export interface RecoverySnapshot {
  date: string
  night_of: string
  available: boolean
  synced_at: string | null
  sleep: {
    start_local: string | null
    end_local: string | null
    total_seconds: number | null
    deep_seconds: number | null
    light_seconds: number | null
    rem_seconds: number | null
    awake_seconds: number | null
    score: number | null
    score_qualifier: string | null
    feedback: string | null
    need_minutes: number | null
    average_hr: number | null
    average_respiration: number | null
    average_spo2: number | null
    lowest_spo2: number | null
    average_stress: number | null
    awake_count: number | null
  }
  hrv: {
    last_night_average: number | null
    last_night_5min_high: number | null
    weekly_average: number | null
    baseline_low: number | null
    baseline_high: number | null
    status: string | null
  }
  resting_hr: number | null
  body_battery: { sleep_charge: number | null; max: number | null; min: number | null }
  previous_7_days: {
    days_with_data: number
    resting_hr_average: number | null
    sleep_seconds_average: number | null
    sleep_score_average: number | null
    hrv_last_night_average: number | null
  }
}

export interface TodayDashboard {
  date: string
  sessions: TodaySession[]
  unlinked_garmin_runs: GarminActivity[]
  recovery: RecoverySnapshot
  garmin: { available: boolean; last_sync: GarminSyncRun | null }
}

export interface RunningState {
  current_month_km: number
  previous_month_km: number
  rolling_7d_km: number
  rolling_28d_km: number
  rolling_28d_weekly_average_km: number
  phase: RunningPhase
  current_capacity_km?: number | null
  current_block_min_km?: number | null
  current_block_max_km?: number | null
  long_term_min_km?: number | null
  long_term_max_km?: number | null
  progression_decision?: 'BUILD' | 'HOLD' | 'DELOAD' | null
  progression_evidence?: string[]
}

export interface ClimbingState {
  phase: ClimbingPhase
}

export interface RecoveryCheckIn {
  id?: number | string
  date: string
  sleep_duration_hours?: number | null
  sleep_quality?: number | null
  energy?: number | null
  motivation?: number | null
  stress?: number | null
  general_soreness?: number | null
  soreness?: Partial<Record<'finger' | 'elbow' | 'shoulder' | 'back' | 'hip' | 'knee' | 'calf' | 'ankle', number>>
  resting_hr?: number | null
  hrv?: number | null
}

export interface SeriesPoint {
  date: string
  value: number
  secondary?: number | null
  label?: string
  confidence?: Confidence | null
  source?: string
  external_activity_id?: string
  activity_average_hr?: number | null
  heart_rate_band?: string
  sample_count?: number
}

export interface WeeklyReview {
  id: number | string
  week_start: string
  status?: 'DRAFT' | 'GENERATED' | 'FINAL'
  summary: {
    total_training_minutes: number
    running_distance_km: number
    climbing_minutes: number
    strength_sessions: number
    rest_days: number
  }
  compliance: Record<'planned' | 'completed' | 'modified' | 'skipped' | 'extra', number>
  running: string[]
  climbing: string[]
  recovery: string[]
  key_findings: string[]
  next_week: string[]
  source?: AdaptationSource
}

export interface ReviewPlanProposal {
  id: number | string
  cadence: 'WEEKLY' | 'MONTHLY'
  period_start: string
  period_end: string
  target_start: string
  target_end: string
  deterministic_summary: Record<string, unknown>
  review: {
    summary: string
    running_analysis: string
    climbing_analysis: string
    recovery_analysis: string
    goal_progress?: string
    key_findings: string[]
  }
  proposed_plan: WeeklyPlanPreview | MonthlyBlockPreview
  status: 'PREVIEW' | 'APPROVED' | 'CANCELLED'
  source: 'AI'
  model?: string | null
  approval_result?: Record<string, unknown>
  created_at: string
  approved_at?: string | null
}

export interface WeeklyPlanPreview {
  summary: string
  running_target_km: number
  running_objectives: string[]
  climbing_objectives: string[]
  sessions: Array<{
    date: string
    start_time?: string | null
    workout_kind: WorkoutKind
    session_type: string
    title: string
    description: string
    planned_duration_minutes?: number | null
    planned_distance_km?: number | null
    target_rpe?: number | null
    priority: 'LOW' | 'NORMAL' | 'HIGH'
    structured_blocks: Array<Record<string, unknown>>
  }>
  warnings: string[]
}

export interface MonthlyBlockPreview {
  running_phase: string
  climbing_phase: string
  running_objectives: string[]
  climbing_objectives: string[]
  weekly_running_volume_targets: number[]
  quality_session_guidance: string
  long_run_guidance: string
  climbing_frequency_guidance: string
  climbing_focus: string[]
  supporting_strength_guidance: string
  progression_criteria: string[]
  hold_criteria: string[]
  deload_criteria: string[]
}

export interface ExtractionField<T = string | number | null> {
  value: T
  confidence: Confidence
  source: string
}

export interface WorkoutExtraction {
  workout_kind: ExtractionField<WorkoutKind | null>
  activity_type: ExtractionField<string | null>
  session_type: ExtractionField<string | null>
  title: ExtractionField<string | null>
  date: ExtractionField<string | null>
  distance_km: ExtractionField<number | null>
  duration_minutes: ExtractionField<number | null>
  rpe: ExtractionField<number | null>
  average_pace: ExtractionField<string | null>
  average_hr: ExtractionField<number | null>
  max_hr: ExtractionField<number | null>
  elevation_m: ExtractionField<number | null>
  cadence: ExtractionField<number | null>
  power_w: ExtractionField<number | null>
  board_name: ExtractionField<string | null>
  angle: ExtractionField<number | null>
  splits: ExtractionField<string[] | null>
  intervals: ExtractionField<string[] | null>
  notes?: ExtractionField<string | null>
}

export interface ApiList<T> {
  items: T[]
  total?: number
}

export interface AppSettings {
  gym_name: string
  grade_display: 'FONT' | 'V_SCALE' | 'BOTH'
  retain_screenshots: boolean
  retain_audio: boolean
  database_path?: string | null
  demo_data_present?: boolean
  engine: {
    base_stress_divisor: number
    base_stress_cap: number
    hard_attempt_threshold: number
    hard_attempt_increment: number
    hard_attempt_cap: number
    readiness_good_threshold: number
    readiness_moderate_threshold: number
    half_lives: Record<FatigueDomain, number>
  }
}

export interface GarminActivity {
  id: number
  external_activity_id: string
  date: string
  title: string
  distance_km: number | null
  timer_seconds: number | null
  elapsed_seconds: number | null
  moving_seconds: number | null
  metrics: Record<string, number | string | null>
  split_summaries: Array<Record<string, unknown>>
  laps?: GarminLap[]
  laps_meta?: GarminLapsMeta
  workouts: Array<Record<string, unknown>>
  completed_session: CompletedSession | null
  link_status: 'CREATED' | 'MATCHED' | 'NEEDS_MATCH' | 'INCOMPLETE' | 'EXCLUDED' | 'UNLINKED'
  candidate_session_ids: number[]
  needs_review: boolean
  detail_synced_at: string | null
}

export interface GarminSyncRun {
  id: number
  status: 'RUNNING' | 'SUCCESS' | 'PARTIAL' | 'FAILED'
  start_date: string
  end_date: string
  started_at: string
  completed_at: string | null
  counts: Record<string, number>
  errors: string[]
}

export interface GarminDailyMetric {
  date: string
  sleep_seconds: number | null
  sleep_score: number | null
  resting_hr: number | null
  hrv_last_night: number | null
  hrv_weekly_average: number | null
  hrv_status: string | null
  stress_average: number | null
  body_battery_min: number | null
  body_battery_max: number | null
  steps: number | null
  sections: Record<string, { status: 'AVAILABLE' | 'ERROR' | 'MISSING'; attempted_at: string; observed_at: string | null; missing_fields?: string[] }>
  synced_at: string
}

export interface GarminDataStatus {
  available: boolean
  today: string
  timezone: string
  activity_count: number
  daily_count: number
  first_activity_date: string | null
  last_activity_date: string | null
  runs: GarminSyncRun[]
  days: GarminDailyMetric[]
}

export interface SessionGarminSync {
  session: CompletedSession
  garmin_activity_id: string
  laps: number
  strides: number
  errors: string[]
}

export interface RecoveryDay {
  date: string
  resting_hr: number | null
  resting_hr_7d: number | null
  hrv_last_night: number | null
  hrv_7d: number | null
  hrv_weekly_average: number | null
  hrv_baseline_low: number | null
  hrv_baseline_high: number | null
  hrv_status: string | null
  sleep_seconds: number | null
  sleep_score: number | null
  body_battery_sleep_charge: number | null
  stress_average: number | null
}

export interface TrendStats {
  average: number | null
  min: number | null
  max: number | null
  latest: number | null
  latest_date: string | null
  days: number
}

export interface RecoveryTrend {
  start: string
  end: string
  days: RecoveryDay[]
  summary: { resting_hr: TrendStats; hrv_last_night: TrendStats; sleep_seconds: TrendStats; sleep_score: TrendStats }
}

export interface NightDetail extends RecoverySnapshot {
  score_components: Array<{ key: string; label: string; qualifier: string | null; value: number | null; optimal_start: number | null; optimal_end: number | null }>
  sleep_need: { baseline_minutes: number | null; actual_minutes: number | null; feedback: string | null; training_feedback: string | null; hrv_adjustment: string | null; sleep_history_adjustment: string | null } | null
  nap_seconds: number | null
  insight: string | null
  personalized_insight: string | null
  breathing_disruption: string | null
  hrv_feedback: string | null
  hrv_readings: Array<{ time_local: string; hrv: number }>
  previous_nights: RecoveryDay[]
}

export interface RunTotals {
  start: string
  end: string
  days: number
  runs: number
  km: number
  seconds: number
  elevation_m: number
  average_pace_seconds_per_km: number | null
  longest_km: number | null
  km_per_week: number | null
  quality_runs: number
  long_runs: number
}

export interface CalendarRun {
  id: number
  date: string
  start_time: string | null
  duration_minutes: number
  session_type: string
  title: string
  distance_km: number | null
  average_pace_seconds_per_km: number | null
  average_hr: number | null
  elevation_m: number | null
  rpe: number | null
  garmin: boolean
  laps: number
  strides: number
}

export interface CalendarRange {
  start: string
  end: string
  days: Record<string, { km: number; seconds: number; runs: CalendarRun[] }>
  totals: RunTotals
  previous: RunTotals
}

export type TrendRange = '7d' | '1m' | '3m' | '1y'
export type TrendMetric = 'km' | 'seconds' | 'elevation_m' | 'runs'

export interface TrendBucket {
  start: string
  end: string
  km: number
  seconds: number
  elevation_m: number
  runs: number
  rolling_km: number
  rolling_seconds: number
  rolling_elevation_m: number
  rolling_runs: number
}

export interface TrainingTrend {
  range: TrendRange
  bucket_days: number
  rolling_label: string
  series: TrendBucket[]
  current: RunTotals
  previous: RunTotals
}

export interface HeartRateZone { zone: number; label: string; min_bpm: number | null; max_bpm: number | null }

export interface ZoneSettings {
  model: string
  lactate_threshold_hr: number | null
  lactate_threshold_source: 'ATHLETE' | 'GARMIN_WATCH' | null
  max_hr: number | null
  max_hr_source: 'ATHLETE' | 'GARMIN_WATCH' | null
  athlete_lactate_threshold_hr: number | null
  athlete_max_hr: number | null
  watch: { calc_type: string | null; max_hr: number | null; threshold_hr: number | null; zone_high_bpm: number[]; date: string } | null
  zones: HeartRateZone[]
}

export interface WeeklyZones {
  end: string
  weeks: number
  settings: ZoneSettings
  buckets: Array<{ start: string; end: string; runs: number; runs_with_hr: number; zone_seconds: number[] }>
  total_zone_seconds: number[]
  runs: number
  runs_with_hr: number
}

export interface BestEffort {
  name: string
  distance_m: number
  seconds: number
  pace_seconds_per_km: number
  start_km?: number
  average_hr?: number | null
  session_id: number
  date: string
  title: string
  session_type: string
}

export interface RecordDistance {
  name: string
  distance_m: number
  all_time: BestEffort
  last_365_days: BestEffort | null
  last_90_days: BestEffort | null
  top: BestEffort[]
  efforts: number
  history: Array<{ date: string; seconds: number; session_id: number }>
}

export interface PersonalRecords { runs: number; runs_with_data: number; distances: RecordDistance[] }

export type StreamKey = 'pace' | 'hr' | 'elevation' | 'cadence' | 'power' | 'gct' | 'stride' | 'vertical_oscillation'

export interface RunStreams {
  session_id: number
  points: number
  series: Partial<Record<StreamKey | 't' | 'd', Array<number | null>>>
  laps: Array<{ lap: number; start_km: number; end_km: number }>
  zones: HeartRateZone[]
  zone_seconds: number[]
  lactate_threshold_hr: number | null
}

export interface RepView {
  distance_m: number | null
  timer_seconds: number | null
  pace_seconds_per_km: number | null
  grade_adjusted_pace_seconds_per_km: number | null
  average_hr: number | null
  max_hr: number | null
  average_power_w: number | null
  average_cadence_spm: number | null
}

export interface ComparableRun {
  session_id: number
  date: string
  title: string
  session_type: string
  distance_km: number | null
  timer_seconds: number | null
  pace_seconds_per_km: number | null
  grade_adjusted_pace_seconds_per_km: number | null
  average_hr: number | null
  metres_per_beat: number | null
  decoupling_percent: number | null
  cadence_spm: number | null
  power_w: number | null
  temperature_c: number | null
  rpe: number | null
  reps: RepView[]
}

export interface SimilarRuns {
  mode: 'INTERVALS' | 'CONTINUOUS'
  rep_detection: 'WORKOUT_STEPS' | 'LAP_PACE' | null
  rule: string
  reference: ComparableRun
  matches: ComparableRun[]
  extra: ComparableRun | null
  total_matches: number
}

export interface FitBackfillStatus { total: number; missing: number; parser_version: number }
export interface FitBackfillResult extends FitBackfillStatus { downloaded: number; reparsed: number; failed: string[]; errors: string[] }
