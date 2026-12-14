import { api } from '../api/client'
import { useResource } from '../api/hooks'
import { formatDate, formatNumber } from '../lib/format'
import type { NightDetail as NightDetailData, RecoveryDay } from '../types'
import { Card, ErrorPanel, LoadingGrid, Pill, formatEnum } from './ui'

function hours(seconds: number | null | undefined): string {
  if (seconds == null) return '—'
  const minutes = Math.round(seconds / 60)
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m`
}

function show(value: number | null | undefined, suffix = '', digits = 0): string {
  return value == null ? '—' : `${formatNumber(value, digits)}${suffix}`
}

function clockOfDay(value: string | null | undefined): string {
  return value && value.length >= 16 ? value.slice(11, 16) : '—'
}

const qualifierTone = (qualifier: string | null): 'good' | 'moderate' | 'low' | 'neutral' =>
  qualifier === 'EXCELLENT' || qualifier === 'GOOD' ? 'good' : qualifier === 'FAIR' ? 'moderate' : qualifier === 'POOR' ? 'low' : 'neutral'

export function NightDetail({ date }: { date: string }): React.JSX.Element {
  const resource = useResource(() => api.recoveryNight(date), [date])
  if (resource.loading) return <LoadingGrid count={2} />
  if (resource.error || !resource.data) return <ErrorPanel message={resource.error?.message} onRetry={resource.reload} />
  return <NightDetailView night={resource.data} />
}

export function NightDetailView({ night }: { night: NightDetailData }): React.JSX.Element {
  const { sleep, hrv, body_battery: battery } = night
  const stages: Array<[string, number | null, string]> = [['Deep', sleep.deep_seconds, 'deep'], ['Light', sleep.light_seconds, 'light'], ['REM', sleep.rem_seconds, 'rem'], ['Awake', sleep.awake_seconds, 'awake']]
  const total = stages.reduce((sum, [, value]) => sum + (value ?? 0), 0)
  if (!night.available) return <p className="muted">Garmin has no sleep or recovery data for the night of {night.night_of} yet. Sync Garmin after your watch has uploaded.</p>
  return <div className="night-detail stack-form">
    <div className="night-hero">
      <div><span>Night of {formatDate(night.night_of, { weekday: 'short', day: 'numeric', month: 'short' })}</span><strong>{hours(sleep.total_seconds)}</strong><small>{clockOfDay(sleep.start_local)} → {clockOfDay(sleep.end_local)}{night.nap_seconds ? ` · nap ${hours(night.nap_seconds)}` : ''}</small></div>
      <div><span>Sleep score</span><strong>{show(sleep.score)}</strong>{sleep.score_qualifier && <Pill tone={qualifierTone(sleep.score_qualifier)}>{sleep.score_qualifier}</Pill>}</div>
      <div><span>Overnight HRV</span><strong>{show(hrv.last_night_average, ' ms')}</strong>{hrv.status && <Pill tone={hrv.status === 'BALANCED' ? 'good' : 'moderate'}>{formatEnum(hrv.status)}</Pill>}</div>
      <div><span>Resting HR</span><strong>{show(night.resting_hr, ' bpm')}</strong><small>7-day avg {show(night.previous_7_days.resting_hr_average, ' bpm', 1)}</small></div>
    </div>
    {total > 0 && <Card title="Sleep stages">
      <div className="sleep-stage-bar tall">{stages.map(([label, value, key]) => value ? <span key={label} className={`stage-${key}`} style={{ flexGrow: value }} title={`${label} ${hours(value)}`} /> : null)}</div>
      <div className="stage-table">{stages.map(([label, value, key]) => <div key={label}><i className={`stage-${key}`} /><span>{label}</span><strong>{hours(value)}</strong><small>{value != null && total ? `${Math.round((value / total) * 100)}%` : '—'}</small></div>)}</div>
    </Card>}
    {night.score_components.length > 0 && <Card title="Sleep score breakdown">
      <div className="garmin-lap-scroll"><table className="garmin-lap-table score-table"><thead><tr><th>Factor</th><th>Value</th><th>Garmin rating</th><th>Optimal range</th></tr></thead>
        <tbody>{night.score_components.map((part) => <tr key={part.key}><td>{part.label}</td><td>{part.value != null ? `${part.value}${part.key.endsWith('Percentage') ? '%' : ''}` : '—'}</td><td>{part.qualifier ? <Pill tone={qualifierTone(part.qualifier)}>{part.qualifier}</Pill> : '—'}</td><td>{part.optimal_start != null && part.optimal_end != null ? optimalRange(part.key, part.optimal_start, part.optimal_end) : '—'}</td></tr>)}</tbody></table></div>
      {(sleep.feedback || night.personalized_insight) && <p className="chart-footnote">Garmin feedback: {[sleep.feedback, night.personalized_insight].filter((item) => item && item !== 'NONE').map((item) => formatEnum(String(item))).join(' · ')}</p>}
    </Card>}
    <Card title="Overnight vitals">
      <dl className="vitals-grid">
        <div><dt>Sleep heart rate</dt><dd>{show(sleep.average_hr, ' bpm')}</dd></div>
        <div><dt>Respiration</dt><dd>{show(sleep.average_respiration, ' brpm')}</dd></div>
        <div><dt>SpO₂ avg / low</dt><dd>{sleep.average_spo2 != null ? `${show(sleep.average_spo2, '%')} / ${show(sleep.lowest_spo2, '%')}` : '—'}</dd></div>
        <div><dt>Sleep stress</dt><dd>{show(sleep.average_stress)}</dd></div>
        <div><dt>Wake-ups</dt><dd>{show(sleep.awake_count)}</dd></div>
        <div><dt>Body Battery overnight</dt><dd>{battery.sleep_charge != null ? `+${formatNumber(battery.sleep_charge)}` : '—'}{battery.max != null ? ` · peak ${formatNumber(battery.max)}` : ''}</dd></div>
        <div><dt>HRV 5-min high</dt><dd>{show(hrv.last_night_5min_high, ' ms')}</dd></div>
        <div><dt>HRV baseline / 7-night avg</dt><dd>{hrv.baseline_low != null ? `${hrv.baseline_low}–${hrv.baseline_high} ms` : '—'} / {show(hrv.weekly_average, ' ms')}</dd></div>
        <div><dt>Sleep need</dt><dd>{night.sleep_need?.actual_minutes != null ? `${hours(night.sleep_need.actual_minutes * 60)}${night.sleep_need.baseline_minutes != null && night.sleep_need.baseline_minutes !== night.sleep_need.actual_minutes ? ` (baseline ${hours(night.sleep_need.baseline_minutes * 60)})` : ''}` : '—'}</dd></div>
        <div><dt>Breathing disruption</dt><dd>{night.breathing_disruption ? formatEnum(night.breathing_disruption) : '—'}</dd></div>
      </dl>
      {night.sleep_need && <p className="chart-footnote">Sleep-need adjustments: {[['Training', night.sleep_need.training_feedback], ['HRV', night.sleep_need.hrv_adjustment], ['Sleep history', night.sleep_need.sleep_history_adjustment]].filter(([, value]) => value).map(([label, value]) => `${label} ${formatEnum(String(value))}`).join(' · ') || '—'}</p>}
    </Card>
    <Card title="HRV through the night">{night.hrv_readings.length > 1 ? <HrvNight readings={night.hrv_readings} low={hrv.baseline_low} high={hrv.baseline_high} /> : <p className="muted">Overnight HRV readings are downloaded for the most recent nights on each Garmin sync. Sync Garmin to load them for this night.</p>}</Card>
    <Card title="Previous 14 nights"><RecoveryTable rows={night.previous_nights} /></Card>
  </div>
}

function optimalRange(key: string, start: number, end: number): string {
  if (key === 'totalDuration') return `${hours(start)}${end !== start ? ` – ${hours(end)}` : ''}`
  return `${formatNumber(start)}–${formatNumber(end)}${key.endsWith('Percentage') ? '%' : ''}`
}

function HrvNight({ readings, low, high }: { readings: Array<{ time_local: string; hrv: number }>; low: number | null; high: number | null }): React.JSX.Element {
  const width = 720
  const height = 180
  const pad = { left: 40, right: 12, top: 12, bottom: 26 }
  const values = readings.map((row) => row.hrv)
  const min = Math.min(...values, low ?? Infinity) - 5
  const max = Math.max(...values, high ?? -Infinity) + 5
  const x = (index: number) => pad.left + (index / (readings.length - 1)) * (width - pad.left - pad.right)
  const y = (value: number) => pad.top + ((max - value) / (max - min)) * (height - pad.top - pad.bottom)
  const points = readings.map((row, index) => `${x(index)},${y(row.hrv)}`).join(' ')
  const labels = [0, Math.floor(readings.length / 2), readings.length - 1]
  return <div className="chart-wrap"><svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Overnight HRV readings">
    {low != null && high != null && <rect className="hrv-band" x={pad.left} y={y(high)} width={width - pad.left - pad.right} height={Math.max(0, y(low) - y(high))} />}
    {[max - 5, (max + min) / 2, min + 5].map((tick) => <g key={tick} className="chart-axis"><line x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} /><text x={pad.left - 6} y={y(tick) + 4} textAnchor="end">{Math.round(tick)}</text></g>)}
    <polyline points={points} className="chart-line chart-primary" />
    {labels.map((index) => <text key={index} className="chart-axis-label" x={x(index)} y={height - 6} textAnchor={index === 0 ? 'start' : index === readings.length - 1 ? 'end' : 'middle'}>{readings[index]!.time_local.slice(11, 16)}</text>)}
  </svg><p className="chart-footnote">{readings.length} readings (ms). Shaded band: Garmin's balanced baseline.</p></div>
}

export function RecoveryTable({ rows }: { rows: RecoveryDay[] }): React.JSX.Element {
  return <div className="garmin-lap-scroll" role="region" aria-label="Daily recovery table" tabIndex={0}>
    <table className="garmin-lap-table recovery-table">
      <thead><tr><th>Date</th><th>RHR</th><th>RHR 7d</th><th>HRV</th><th>HRV 7d</th><th>Baseline</th><th>Status</th><th>Sleep</th><th>Score</th><th>BB +</th><th>Stress</th></tr></thead>
      <tbody>{rows.map((row) => <tr key={row.date}>
        <td>{formatDate(row.date, { weekday: 'short', day: 'numeric', month: 'short' })}</td>
        <td>{show(row.resting_hr)}</td><td>{show(row.resting_hr_7d, '', 1)}</td>
        <td>{show(row.hrv_last_night)}</td><td>{show(row.hrv_7d, '', 1)}</td>
        <td>{row.hrv_baseline_low != null && row.hrv_baseline_high != null ? `${row.hrv_baseline_low}–${row.hrv_baseline_high}` : '—'}</td>
        <td>{row.hrv_status ? formatEnum(row.hrv_status) : '—'}</td>
        <td>{hours(row.sleep_seconds)}</td><td>{show(row.sleep_score)}</td>
        <td>{row.body_battery_sleep_charge != null ? `+${formatNumber(row.body_battery_sleep_charge)}` : '—'}</td>
        <td>{show(row.stress_average)}</td>
      </tr>)}</tbody>
    </table>
  </div>
}
