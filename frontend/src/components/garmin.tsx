import { useState } from 'react'
import { formatNumber, formatPace, formatRaceTime } from '../lib/format'
import type { CompletedSession, EffectiveStride, FitAnalysis, GarminLap, GarminLapsMeta, RecoverySnapshot, StrideCheck, StrideSummary } from '../types'
import { Button, Card, Pill, formatEnum } from './ui'

const dash = '—'

const numberOrNull = (value: unknown): number | null => typeof value === 'number' && Number.isFinite(value) ? value : null

export function paceText(seconds: number | null | undefined): string {
  return seconds ? `${formatPace(seconds)} /km` : dash
}

function clock(seconds: number | null | undefined): string {
  return seconds ? formatRaceTime(seconds) : dash
}

function unit(value: number | null | undefined, suffix: string, digits = 0): string {
  return value == null ? dash : `${formatNumber(value, digits)}${suffix}`
}

function hoursMinutes(seconds: number | null | undefined): string {
  if (seconds == null) return dash
  const minutes = Math.round(seconds / 60)
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m`
}

function clockOfDay(value: string | null | undefined): string {
  return value && value.length >= 16 ? value.slice(11, 16) : dash
}

/** Factual run summary from Garmin (or recorded values for older, non-Garmin runs). */
export function runFacts(session: CompletedSession): Record<string, number | null> {
  const metrics = session.garmin_metrics ?? {}
  const metric = (key: string) => numberOrNull(metrics[key])
  return {
    distance_km: session.distance_km ?? null,
    timer_seconds: session.garmin_timer_seconds ?? session.duration_minutes * 60,
    elapsed_seconds: session.garmin_elapsed_seconds ?? null,
    moving_seconds: session.garmin_moving_seconds ?? null,
    pace: session.average_pace_seconds_per_km ?? metric('average_pace_seconds_per_km'),
    gap: metric('grade_adjusted_pace_seconds_per_km'),
    average_hr: session.average_hr ?? metric('average_hr'),
    max_hr: session.max_hr ?? metric('max_hr'),
    average_power: session.power_w ?? metric('power_w'),
    max_power: metric('max_power_w'),
    normalized_power: metric('normalized_power_w'),
    cadence: session.cadence ?? metric('cadence'),
    max_cadence: metric('max_cadence'),
    ground_contact: metric('ground_contact_time_ms'),
    stride_length_cm: metric('stride_length_cm'),
    vertical_oscillation: metric('vertical_oscillation_cm'),
    vertical_ratio: metric('vertical_ratio_percent'),
    ascent: session.elevation_m ?? metric('elevation_m'),
    descent: metric('elevation_loss_m'),
    aerobic_te: metric('aerobic_training_effect'),
    anaerobic_te: metric('anaerobic_training_effect'),
    training_load: metric('garmin_training_load'),
    calories: metric('calories'),
  }
}

export function RunOverview({ session }: { session: CompletedSession }): React.JSX.Element {
  const facts = runFacts(session)
  const laps = session.garmin_laps ?? []
  const items: Array<[string, string]> = [
    ['Distance', facts.distance_km != null ? `${formatNumber(facts.distance_km, 2)} km` : dash],
    ['Time', clock(facts.timer_seconds)],
    ['Avg pace', paceText(facts.pace)],
    ['Avg GAP', paceText(facts.gap)],
    ['Avg HR', unit(facts.average_hr, ' bpm')],
    ['Max HR', unit(facts.max_hr, ' bpm')],
    ['Avg power', unit(facts.average_power, ' W')],
    ['Cadence', unit(facts.cadence, ' spm')],
  ]
  return <div className="run-overview">
    <div className="run-overview-grid">{items.map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
    {laps.length > 0 && <LapStrip laps={laps} />}
    {(facts.aerobic_te != null || facts.training_load != null) && <p className="run-overview-note">{facts.aerobic_te != null ? `Training effect ${formatNumber(facts.aerobic_te, 1)} aerobic` : ''}{facts.anaerobic_te != null ? ` · ${formatNumber(facts.anaerobic_te, 1)} anaerobic` : ''}{facts.training_load != null ? ` · Load ${formatNumber(facts.training_load)}` : ''}</p>}
  </div>
}

/** A compact pace-per-lap strip: enough to see the session's shape, not the full data. */
function LapStrip({ laps }: { laps: GarminLap[] }): React.JSX.Element {
  const paces = laps.map((lap) => lap.average_pace_seconds_per_km).filter((value): value is number => value != null)
  const fastest = Math.min(...paces)
  const slowest = Math.max(...paces)
  return <div className="lap-strip" aria-label={`${laps.length} laps`}>
    <div className="lap-strip-heading"><strong>{laps.length} laps</strong><span>height = speed · width = distance</span></div>
    <div className="lap-strip-bars">{laps.map((lap) => {
      const pace = lap.average_pace_seconds_per_km
      const share = pace == null || slowest === fastest ? 1 : 0.35 + 0.65 * ((slowest - pace) / (slowest - fastest))
      const width = lap.distance_m != null ? Math.max(4, Math.min(40, lap.distance_m / 50)) : 8
      return <span key={lap.lap} title={`Lap ${lap.lap}: ${lap.distance_m != null ? formatNumber(lap.distance_m / 1000, 2) : dash} km · ${paceText(pace)} · ${unit(lap.average_hr, ' bpm')}`} style={{ height: `${Math.round(share * 100)}%`, flexGrow: width }} />
    })}</div>
  </div>
}

export function RunSummaryGrid({ session }: { session: CompletedSession }): React.JSX.Element {
  const facts = runFacts(session)
  const groups: Array<[string, Array<[string, string]>]> = [
    ['Time & distance', [
      ['Distance', facts.distance_km != null ? `${formatNumber(facts.distance_km, 2)} km` : dash],
      ['Timer time', clock(facts.timer_seconds)],
      ['Moving time', clock(facts.moving_seconds)],
      ['Elapsed time', clock(facts.elapsed_seconds)],
      ['Avg pace', paceText(facts.pace)],
      ['Avg GAP', paceText(facts.gap)],
      ['Ascent / descent', facts.ascent != null || facts.descent != null ? `${unit(facts.ascent, ' m')} / ${unit(facts.descent, ' m')}` : dash],
      ['Calories', unit(facts.calories, ' kcal')],
    ]],
    ['Heart rate & power', [
      ['Avg HR', unit(facts.average_hr, ' bpm')],
      ['Max HR', unit(facts.max_hr, ' bpm')],
      ['Avg power', unit(facts.average_power, ' W')],
      ['Max power', unit(facts.max_power, ' W')],
      ['Normalized power', unit(facts.normalized_power, ' W')],
      ['Training effect', facts.aerobic_te != null ? `${formatNumber(facts.aerobic_te, 1)} aer · ${formatNumber(facts.anaerobic_te, 1)} anaer` : dash],
      ['Garmin load', unit(facts.training_load, '')],
    ]],
    ['Running dynamics', [
      ['Avg cadence', unit(facts.cadence, ' spm')],
      ['Max cadence', unit(facts.max_cadence, ' spm')],
      ['Ground contact', unit(facts.ground_contact, ' ms')],
      ['Stride length', facts.stride_length_cm != null ? `${formatNumber(facts.stride_length_cm / 100, 2)} m` : dash],
      ['Vertical oscillation', unit(facts.vertical_oscillation, ' cm', 1)],
      ['Vertical ratio', unit(facts.vertical_ratio, ' %', 1)],
    ]],
  ]
  const metrics = session.garmin_metrics ?? {}
  const zones = [1, 2, 3, 4, 5].map((zone) => numberOrNull(metrics[`hr_time_in_zone_${zone}_seconds`]))
  return <div className="run-summary">
    {groups.map(([title, rows]) => <section key={title}><h3>{title}</h3><dl>{rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl></section>)}
    {zones.some((value) => value != null) && <section><h3>Time in HR zone</h3><dl>{zones.map((value, index) => <div key={index}><dt>Zone {index + 1}</dt><dd>{clock(value)}</dd></div>)}</dl></section>}
  </div>
}

const lapColumns: Array<{ label: string; title?: string; value: (lap: GarminLap) => string }> = [
  { label: 'Lap', value: (lap) => String(lap.lap) },
  { label: 'Time', value: (lap) => clock(lap.timer_seconds) },
  { label: 'Cumulative', value: (lap) => clock(lap.cumulative_timer_seconds) },
  { label: 'Distance', value: (lap) => lap.distance_m != null ? `${formatNumber(lap.distance_m / 1000, 2)} km` : dash },
  { label: 'Avg pace', value: (lap) => paceText(lap.average_pace_seconds_per_km) },
  { label: 'Avg GAP*', title: 'Estimated grade adjusted pace', value: (lap) => paceText(lap.grade_adjusted_pace_seconds_per_km) },
  { label: 'Avg HR', value: (lap) => unit(lap.average_hr, '') },
  { label: 'Max HR', value: (lap) => unit(lap.max_hr, '') },
  { label: 'Avg W', title: 'Average power', value: (lap) => unit(lap.average_power_w, '') },
  { label: 'Max W', title: 'Max power', value: (lap) => unit(lap.max_power_w, '') },
  { label: 'Cadence', title: 'Average run cadence (spm)', value: (lap) => unit(lap.average_cadence_spm, '') },
  { label: 'GCT', title: 'Average ground contact time (ms)', value: (lap) => unit(lap.average_ground_contact_time_ms, '') },
  { label: 'Stride', title: 'Average stride length (m)', value: (lap) => unit(lap.average_stride_length_m, '', 2) },
  { label: 'V. osc.', title: 'Average vertical oscillation (cm)', value: (lap) => unit(lap.average_vertical_oscillation_cm, '', 1) },
  { label: 'V. ratio', title: 'Average vertical ratio (%)', value: (lap) => unit(lap.average_vertical_ratio_percent, '', 1) },
]

export function GarminLapTable({ laps, meta }: { laps?: GarminLap[]; meta?: GarminLapsMeta }): React.JSX.Element {
  if (!laps?.length) return <Card title="Laps"><p className="muted">No Garmin lap data yet. Use “Sync with Garmin FIT” below to download this run's activity file.</p></Card>
  return <Card title="Laps" action={<Pill tone="run">GARMIN FIT</Pill>}>
    <div className="garmin-lap-scroll" role="region" aria-label="Garmin laps" tabIndex={0}>
      <table className="garmin-lap-table">
        <thead><tr>{lapColumns.map((column) => <th key={column.label} scope="col" title={column.title}>{column.label}</th>)}</tr></thead>
        <tbody>{laps.map((lap) => <tr key={lap.lap} className={lap.intensity && lap.intensity !== 'active' ? 'lap-rest' : undefined}>{lapColumns.map((column) => <td key={column.label} data-label={column.label}>{column.value(lap)}</td>)}</tr>)}</tbody>
      </table>
    </div>
    <p className="chart-footnote">Units: HR bpm · power W · cadence spm · GCT ms · stride m · vertical oscillation cm · vertical ratio %. *GAP per lap is estimated from the FIT file's altitude{meta?.gap_method ? '' : ' (not available for this file)'}; Garmin Connect's own GAP can differ by a few seconds. Activity-level Avg GAP above comes from Garmin.</p>
  </Card>
}

export function RecoveryCard({ recovery, onOpen }: { recovery: RecoverySnapshot; onOpen?: () => void }): React.JSX.Element {
  const { sleep, hrv, body_battery: battery, previous_7_days: week } = recovery
  const stages: Array<[string, number | null, string]> = [['Deep', sleep.deep_seconds, 'deep'], ['Light', sleep.light_seconds, 'light'], ['REM', sleep.rem_seconds, 'rem'], ['Awake', sleep.awake_seconds, 'awake']]
  const total = stages.reduce((sum, [, value]) => sum + (value ?? 0), 0)
  const hrvTone = hrv.status === 'BALANCED' ? 'good' : hrv.status ? 'moderate' : 'neutral'
  const delta = (value: number | null, average: number | null, digits = 0, suffix = '') => value != null && average != null ? `${value - average >= 0 ? '+' : '−'}${formatNumber(Math.abs(value - average), digits)}${suffix} vs 7-day avg` : null
  return <Card className="recovery-card" title="Last night" action={sleep.score != null ? <Pill tone={sleep.score >= 80 ? 'good' : sleep.score >= 60 ? 'moderate' : 'low'}>SLEEP {formatNumber(sleep.score)}{sleep.score_qualifier ? ` · ${sleep.score_qualifier}` : ''}</Pill> : undefined}>
    {!recovery.available ? <p className="muted">No Garmin sleep or recovery data for the night of {recovery.night_of} yet. Sync Garmin after your watch has uploaded.</p> : <>
      <div className="recovery-sleep">
        <div><span>Sleep</span><strong>{hoursMinutes(sleep.total_seconds)}</strong><small>{clockOfDay(sleep.start_local)} → {clockOfDay(sleep.end_local)}{sleep.need_minutes != null ? ` · need ${hoursMinutes(sleep.need_minutes * 60)}` : ''}</small></div>
        {total > 0 && <div className="sleep-stage-bar" aria-label="Sleep stages">{stages.map(([label, value, key]) => value ? <span key={label} className={`stage-${key}`} style={{ flexGrow: value }} title={`${label} ${hoursMinutes(value)}`} /> : null)}</div>}
        {total > 0 && <div className="sleep-stage-legend">{stages.map(([label, value, key]) => <span key={label}><i className={`stage-${key}`} />{label} {hoursMinutes(value)}</span>)}</div>}
      </div>
      <div className="recovery-metrics">
        <div><span>Overnight HRV</span><strong>{unit(hrv.last_night_average, ' ms')}</strong>{hrv.status && <Pill tone={hrvTone}>{formatEnum(hrv.status)}</Pill>}<small>{hrv.baseline_low != null && hrv.baseline_high != null ? `Baseline ${hrv.baseline_low}–${hrv.baseline_high} ms · 7-night avg ${unit(hrv.weekly_average, ' ms')}` : dash}</small></div>
        <div><span>Resting HR</span><strong>{unit(recovery.resting_hr, ' bpm')}</strong><small>{delta(recovery.resting_hr, week.resting_hr_average, 0, ' bpm') ?? dash}</small></div>
        <div><span>Body Battery</span><strong>{battery.sleep_charge != null ? `+${formatNumber(battery.sleep_charge)}` : dash}</strong><small>{battery.max != null ? `charged overnight · peak ${formatNumber(battery.max)}` : 'charged overnight'}</small></div>
        <div><span>Sleep HR · stress</span><strong>{unit(sleep.average_hr, ' bpm')}</strong><small>{sleep.average_stress != null ? `avg stress ${formatNumber(sleep.average_stress)}` : dash}{sleep.awake_count != null ? ` · ${formatNumber(sleep.awake_count)} wake-ups` : ''}</small></div>
        <div><span>Respiration · SpO₂</span><strong>{unit(sleep.average_respiration, ' brpm')}</strong><small>{sleep.average_spo2 != null ? `SpO₂ ${formatNumber(sleep.average_spo2)}% (low ${unit(sleep.lowest_spo2, '%')})` : dash}</small></div>
      </div>
    </>}
    {onOpen && <Button variant="ghost" icon="chevron" onClick={onOpen}>Sleep &amp; recovery details</Button>}
  </Card>
}

const REASONS: Record<string, string> = {
  STARTS_IN_FIRST_60S: 'starts in first 60 s',
  ISOLATED: 'isolated',
  PART_OF_SET: 'part of a set',
  SETTLES_TO_STEADY_PACE: 'settles straight into steady pace',
  NO_MATCHING_POWER_SURGE: 'no matching power surge',
  POWER_SURGE: 'power surge',
  LONG_RAMP: 'long ramp > 30 s',
  MODEST_PEAK: 'peak < 1.8× baseline',
}
const CLASS_LABEL: Record<EffectiveStride['effective_classification'], string> = { STRIDE: 'Stride', STARTUP_ACCELERATION: 'Startup acceleration', NOT_STRIDE: 'Not a stride' }

function strideRows(analysis: FitAnalysis, summary?: StrideSummary): EffectiveStride[] {
  if (summary?.rows) return summary.rows
  return analysis.strides.map((row) => ({ ...row, effective_classification: row.classification ?? 'STRIDE', classification_source: 'DETECTED' }))
}

/** Front/back halves and detected fast parts, both derived from the FIT per-second records. */
export function RunAnalysis({ analysis, summary, onStrideCheck }: { analysis?: FitAnalysis; summary?: StrideSummary; onStrideCheck?: (check: StrideCheck | null) => Promise<void> }): React.JSX.Element | null {
  const [saving, setSaving] = useState(false)
  if (!analysis) return null
  const [first, second] = analysis.halves
  const rows = strideRows(analysis, summary)
  const strides = rows.filter((row) => row.effective_classification === 'STRIDE').length
  const startups = rows.filter((row) => row.effective_classification === 'STARTUP_ACCELERATION').length
  const check = summary?.athlete_check ?? null
  const extra = [startups ? `${startups} startup acceleration${startups > 1 ? 's' : ''}` : '', rows.length - strides - startups ? `${rows.length - strides - startups} corrected by you` : ''].filter(Boolean).join(' · ')
  const change = async (value: string) => {
    if (!onStrideCheck) return
    setSaving(true)
    try { await onStrideCheck(value === '' ? null : value as StrideCheck) } finally { setSaving(false) }
  }
  return <Card title="From the FIT file" action={<Pill>DERIVED</Pill>}>
    {first && second && <div className="run-halves">{[first, second].map((half) => <div key={half.half}><span>{half.half === 'FIRST' ? 'First half' : 'Second half'}</span><strong>{paceText(half.pace_seconds_per_km)}</strong><small>{clock(half.timer_seconds)} · {unit(half.average_hr, ' bpm', 1)} · {unit(half.average_power_w, ' W')}</small></div>)}</div>}
    <div className="stride-heading">
      <h3 className="run-analysis-heading">Strides · {strides}{extra ? ` (${extra})` : ''}</h3>
      {onStrideCheck && <label className="stride-check"><span>Your record</span><select aria-label="Strides in this run" value={check ?? ''} disabled={saving} onChange={(event) => void change(event.target.value)}><option value="">Not confirmed · use detection</option><option value="NONE">No strides in this run</option><option value="PRESENT">I did strides</option></select></label>}
    </div>
    {check === 'NONE' && <p className="stride-note">You confirmed this run had no strides, so none of the fast parts below count as strides.</p>}
    {check === 'PRESENT' && !strides && <p className="stride-note">You confirmed strides, but no fast part met the detection rule (the watch may have missed short or slow ones).</p>}
    {rows.length ? <div className="garmin-lap-scroll"><table className="garmin-lap-table stride-table">
      <thead><tr><th>#</th><th>Class</th><th>Start</th><th>Fast</th><th>Best 6 s</th><th>To next</th><th>Jog</th><th>Jog pace</th><th>Max HR</th><th>Why</th></tr></thead>
      <tbody>{rows.map((stride) => {
        const evidence = stride.classification_evidence
        const why = stride.classification_source === 'ATHLETE' ? 'your record: no strides' : (stride.classification_reasons ?? []).map((code) => REASONS[code] ?? code).join(', ')
        const detail = evidence ? `Starts at ${clock(evidence.start_seconds)} · peak ${evidence.peak_speed_ratio}× baseline speed · power ${evidence.peak_power_ratio != null ? `${evidence.peak_power_ratio}×` : '—'} · after it ${evidence.exit_speed_ratio != null ? `${evidence.exit_speed_ratio}×` : '—'} baseline · set of ${evidence.set_size}` : 'Parsed before classification existed'
        return <tr key={stride.stride} className={`stride-${stride.effective_classification.toLowerCase()}`}>
          <td>{stride.stride}</td>
          <td><Pill tone={stride.effective_classification === 'STRIDE' ? 'run' : 'neutral'}>{CLASS_LABEL[stride.effective_classification]}</Pill>{stride.classification_confidence && stride.classification_source === 'DETECTED' ? <small className="stride-confidence">{stride.classification_confidence.toLowerCase()}</small> : null}</td>
          <td>{formatNumber(stride.start_km, 2)} km<small className="stride-confidence">{clock(stride.start_timer_seconds)}</small></td>
          <td>{formatNumber(stride.fast_seconds)} s</td>
          <td>{paceText(stride.best_6s_pace_seconds_per_km)}</td>
          <td>{stride.recovery_until === 'END' ? `end ${clock(stride.recovery_seconds)}` : stride.recovery_until === 'NONE' ? 'alone' : clock(stride.recovery_seconds)}</td>
          <td>{clock(stride.jog_seconds)}</td>
          <td>{paceText(stride.jog_pace_seconds_per_km)}</td>
          <td>{unit(stride.max_hr_within_15s, '')}</td>
          <td className="stride-why" title={detail}>{why}</td>
        </tr>
      })}</tbody>
    </table></div> : <p className="muted">No strides detected.</p>}
    <p className="chart-footnote">Fast parts are bursts of 5–45 s whose best 6-second speed (watch speed) reaches 1.55× this run's median pace ({paceText(analysis.stride_baseline_pace_seconds_per_km)}). An isolated one that starts in the first 60 s is labelled a startup acceleration, not a stride; duration, peak speed, power and whether you settle straight into steady pace are checked and shown. Your own record overrides detection.</p>
  </Card>
}
