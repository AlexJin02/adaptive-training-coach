import { useMemo, useRef, useState } from 'react'
import { api } from '../api/client'
import { useResource } from '../api/hooks'
import { formatDate, formatNumber, formatPace } from '../lib/format'
import type { ComparableRun, HeartRateZone, RunStreams, SimilarRuns, StreamKey, WeeklyZones, ZoneSettings } from '../types'
import { Button, Card, EmptyState, ErrorPanel, Field, InlineNotice, LoadingGrid, Pill, Tabs } from './ui'

export function clock(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return '—'
  const total = Math.round(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`
}

const pace = (value: number | null | undefined): string => value ? `${formatPace(value)} /km` : '—'

export function zoneRange(zone: HeartRateZone): string {
  if (zone.min_bpm == null) return `< ${(zone.max_bpm ?? 0) + 1}`
  if (zone.max_bpm == null) return `≥ ${zone.min_bpm}`
  return `${zone.min_bpm}–${zone.max_bpm}`
}

/** Horizontal stacked bar of time in each heart-rate zone. */
export function ZoneBar({ zones, seconds, compact = false }: { zones: HeartRateZone[]; seconds: number[]; compact?: boolean }): React.JSX.Element | null {
  const total = seconds.reduce((sum, value) => sum + value, 0)
  if (!zones.length || !total) return null
  return <div className={`zone-bar ${compact ? 'compact' : ''}`}>
    <div className="zone-bar-track" role="img" aria-label={zones.map((zone, index) => `Zone ${zone.zone} ${Math.round((seconds[index] ?? 0) / total * 100)}%`).join(', ')}>
      {zones.map((zone, index) => (seconds[index] ?? 0) > 0 && <span key={zone.zone} className={`zone-${zone.zone}`} style={{ flexGrow: seconds[index] }} title={`Z${zone.zone} ${zoneRange(zone)} bpm · ${clock(seconds[index])}`} />)}
    </div>
    {!compact && <div className="zone-bar-legend">{zones.map((zone, index) => <div key={zone.zone}>
      <i className={`zone-${zone.zone}`} />
      <span><strong>Z{zone.zone}</strong> {zoneRange(zone)}</span>
      <span>{clock(seconds[index])}</span>
      <small>{Math.round((seconds[index] ?? 0) / total * 100)}%</small>
    </div>)}</div>}
  </div>
}

// ---------------------------------------------------------------------------------------
// Per-run charts

const STREAMS: Record<StreamKey, { label: string; unit: string; format: (value: number) => string; invert?: boolean }> = {
  pace: { label: 'Pace', unit: '/km', format: (value) => formatPace(value), invert: true },
  hr: { label: 'Heart rate', unit: 'bpm', format: (value) => formatNumber(value, 0) },
  elevation: { label: 'Elevation', unit: 'm', format: (value) => formatNumber(value, 0) },
  cadence: { label: 'Cadence', unit: 'spm', format: (value) => formatNumber(value, 0) },
  power: { label: 'Power', unit: 'W', format: (value) => formatNumber(value, 0) },
  gct: { label: 'Ground contact', unit: 'ms', format: (value) => formatNumber(value, 0) },
  stride: { label: 'Stride length', unit: 'm', format: (value) => formatNumber(value, 2) },
  vertical_oscillation: { label: 'Vertical oscillation', unit: 'cm', format: (value) => formatNumber(value, 1) },
}
const DEFAULT_STREAMS: StreamKey[] = ['pace', 'hr', 'elevation']

function quantile(sorted: number[], q: number): number {
  if (!sorted.length) return 0
  const position = (sorted.length - 1) * q
  const low = Math.floor(position)
  const high = Math.ceil(position)
  return (sorted[low] ?? 0) + ((sorted[high] ?? 0) - (sorted[low] ?? 0)) * (position - low)
}

export function RunCharts({ sessionId }: { sessionId: number }): React.JSX.Element {
  const resource = useResource(() => api.runStreams(sessionId), [sessionId])
  return <Card title="Charts" action={<Pill>FIT</Pill>}>
    {resource.loading ? <LoadingGrid count={1} /> : resource.error ? <InlineNotice>{resource.error.message}</InlineNotice> : resource.data && <RunChartsView data={resource.data} />}
  </Card>
}

export function RunChartsView({ data: raw }: { data: RunStreams }): React.JSX.Element {
  const data: RunStreams = useMemo(() => ({ ...raw, series: raw.series ?? {}, laps: raw.laps ?? [], zones: raw.zones ?? [], zone_seconds: raw.zone_seconds ?? [] }), [raw])
  const available = (Object.keys(STREAMS) as StreamKey[]).filter((key) => (data.series[key] ?? []).some((value) => value != null))
  const [selected, setSelected] = useState<StreamKey[]>(DEFAULT_STREAMS.filter((key) => available.includes(key)))
  const [axis, setAxis] = useState<'distance' | 'time'>('distance')
  const [hover, setHover] = useState<number | null>(null)
  const xs = useMemo(() => (axis === 'distance' ? data.series.d : data.series.t) ?? [], [axis, data])
  const valid = xs.map((value) => value ?? 0)
  const xMax = Math.max(1e-6, ...valid)
  const toggle = (key: StreamKey) => setSelected((current) => current.includes(key) ? current.filter((item) => item !== key) : [...current, key])
  const d = data.series.d ?? []
  const t = data.series.t ?? []
  const lapX = data.laps.slice(0, -1).map((lap) => {
    if (axis === 'distance') return lap.end_km
    const index = d.findIndex((value) => value != null && value >= lap.end_km)
    return index >= 0 ? t[index] ?? null : null
  }).filter((value): value is number => value != null)
  const index = hover
  const readout = index == null ? null : <div className="stream-readout" aria-live="polite">
    <span><strong>{formatNumber(d[index] ?? 0, 2)} km</strong></span>
    <span>{clock(t[index])}</span>
    {selected.map((key) => { const value = data.series[key]?.[index]; return <span key={key}>{STREAMS[key].label} <strong>{value == null ? '—' : `${STREAMS[key].format(value)} ${STREAMS[key].unit}`}</strong></span> })}
  </div>
  if (!available.length) return <EmptyState icon="activity" title="No chartable data" message="This FIT file has no per-second records." />
  return <div className="run-charts">
    <div className="run-charts-controls">
      <div className="stream-chips" role="group" aria-label="Chart metrics">{available.map((key) => <button key={key} type="button" aria-pressed={selected.includes(key)} className={selected.includes(key) ? 'active' : ''} onClick={() => toggle(key)}>{STREAMS[key].label}</button>)}</div>
      <Tabs label="Chart x-axis" value={axis} onChange={(value) => { setAxis(value); setHover(null) }} items={[{ value: 'distance', label: 'Distance' }, { value: 'time', label: 'Time' }]} />
    </div>
    {readout ?? <div className="stream-readout muted">Move over a chart to read values. Dashed lines mark laps.</div>}
    {selected.filter((key) => available.includes(key)).map((key) => <StreamChart key={key} metric={key} xs={xs} xMax={xMax} values={data.series[key] ?? []} laps={lapX} hover={hover} onHover={setHover} axis={axis} zones={key === 'hr' ? data.zones : []} />)}
    {data.zones.length > 0 && data.zone_seconds.some((value) => value > 0) && <div className="run-zone-summary"><h3 className="run-analysis-heading">Time in heart-rate zones · LTHR {data.lactate_threshold_hr} bpm</h3><ZoneBar zones={data.zones} seconds={data.zone_seconds} /></div>}
  </div>
}

function StreamChart({ metric, xs, xMax, values, laps, hover, onHover, axis, zones }: { metric: StreamKey; xs: Array<number | null>; xMax: number; values: Array<number | null>; laps: number[]; hover: number | null; onHover: (index: number | null) => void; axis: 'distance' | 'time'; zones: HeartRateZone[] }): React.JSX.Element {
  const spec = STREAMS[metric]
  const width = 900
  const height = 120
  const pad = { left: 52, right: 10, top: 8, bottom: 18 }
  const numbers = values.filter((value): value is number => value != null).sort((a, b) => a - b)
  // Robust scale: ignore the extreme 1% (standing still, GPS spikes) so the run itself is readable.
  let low = quantile(numbers, metric === 'elevation' ? 0 : 0.01)
  let high = quantile(numbers, metric === 'elevation' ? 1 : 0.99)
  if (high - low < (metric === 'elevation' ? 10 : 1e-6)) { const mid = (high + low) / 2; const half = metric === 'elevation' ? 5 : Math.max(1, Math.abs(mid) * 0.05); low = mid - half; high = mid + half }
  const margin = (high - low) * 0.08
  low -= margin; high += margin
  const plotH = height - pad.top - pad.bottom
  const x = (value: number) => pad.left + (value / xMax) * (width - pad.left - pad.right)
  const y = (value: number) => {
    const clamped = Math.min(high, Math.max(low, value))
    const ratio = (clamped - low) / (high - low)
    return pad.top + (spec.invert ? ratio : 1 - ratio) * plotH
  }
  let path = ''
  let pen = false
  values.forEach((value, index) => {
    const xv = xs[index]
    if (value == null || xv == null) { pen = false; return }
    path += `${pen ? 'L' : 'M'}${x(xv).toFixed(1)},${y(value).toFixed(1)}`
    pen = true
  })
  const area = metric === 'elevation' && path ? `${path}L${x(xMax).toFixed(1)},${pad.top + plotH}L${pad.left},${pad.top + plotH}Z` : null
  const ticks = [high - margin, (high + low) / 2, low + margin]
  const xTicks = axis === 'distance' ? Array.from({ length: Math.floor(xMax) + 1 }, (_, i) => i).filter((km) => km % Math.max(1, Math.ceil(xMax / 10)) === 0) : Array.from({ length: Math.floor(xMax / 600) + 1 }, (_, i) => i * 600).filter((_tick, i) => i % Math.max(1, Math.ceil(xMax / 6000)) === 0)
  const locate = (event: React.MouseEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    const vx = ((event.clientX - box.left) / box.width) * width
    const target = ((vx - pad.left) / (width - pad.left - pad.right)) * xMax
    let best = 0
    let distance = Infinity
    xs.forEach((value, index) => { if (value != null && Math.abs(value - target) < distance) { distance = Math.abs(value - target); best = index } })
    onHover(best)
  }
  const hx = hover != null ? xs[hover] : null
  const hy = hover != null ? values[hover] : null
  return <div className={`stream-chart stream-${metric}`}>
    <div className="stream-label"><strong>{spec.label}</strong><span>{spec.unit}</span></div>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${spec.label} over ${axis}`} onMouseMove={locate} onMouseLeave={() => onHover(null)}>
      {zones.filter((zone) => zone.min_bpm != null).map((zone) => {
        const top = zone.max_bpm != null ? y(zone.max_bpm + 1) : pad.top
        const bottom = y(zone.min_bpm!)
        return bottom > top ? <rect key={zone.zone} className={`zone-band zone-${zone.zone}`} x={pad.left} width={width - pad.left - pad.right} y={top} height={bottom - top} /> : null
      })}
      {ticks.map((tick) => <g key={tick} className="chart-axis"><line x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} /><text x={pad.left - 6} y={y(tick) + 3} textAnchor="end">{spec.format(tick)}</text></g>)}
      {laps.map((lap) => <line key={lap} className="stream-lap" x1={x(lap)} x2={x(lap)} y1={pad.top} y2={pad.top + plotH} />)}
      {area && <path className="stream-area" d={area} />}
      <path className="stream-line" d={path} />
      {xTicks.map((tick) => <text key={tick} className="chart-axis-label" x={x(tick)} y={height - 4} textAnchor="middle">{axis === 'distance' ? `${tick} km` : clock(tick)}</text>)}
      {hx != null && <line className="stream-cursor" x1={x(hx)} x2={x(hx)} y1={pad.top} y2={pad.top + plotH} />}
      {hx != null && hy != null && <circle className="stream-dot" cx={x(hx)} cy={y(hy)} r="3.5" />}
    </svg>
  </div>
}

// ---------------------------------------------------------------------------------------
// Weekly zones (Calendar)

export function WeeklyZonesCard({ today }: { today: string }): React.JSX.Element {
  const [weeks, setWeeks] = useState<'4' | '12' | '26' | '52'>('12')
  const resource = useResource(() => api.reviewZones(Number(weeks), today), [weeks, today])
  return <Card className="trend-card">
    <div className="trend-heading">
      <div><span className="eyebrow">HEART-RATE ZONES</span><h2>Time in zone per 7 days</h2><p className="muted">From every second of heart rate in your FIT files, in rolling 7-day blocks ending today.</p></div>
      <Tabs label="Zone range" value={weeks} onChange={setWeeks} items={[{ value: '4', label: '4W' }, { value: '12', label: '12W' }, { value: '26', label: '6M' }, { value: '52', label: '1Y' }]} />
    </div>
    {resource.loading ? <LoadingGrid count={1} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : resource.data && <WeeklyZonesView data={resource.data} />}
  </Card>
}

export function WeeklyZonesView({ data }: { data: WeeklyZones }): React.JSX.Element {
  const [hover, setHover] = useState<number | null>(null)
  const zones = data.settings?.zones ?? []
  if (!zones.length || !data.buckets) return <EmptyState icon="heart" title="No lactate threshold yet" message="Set your lactate threshold heart rate in Settings, or sync a run so the app can read the one your watch uses." />
  if (!data.total_zone_seconds.some((value) => value > 0)) return <EmptyState icon="heart" title="No heart-rate data in this range" message={data.runs ? `${data.runs} runs here have no FIT file yet. Download them under Data Sources → FIT files.` : 'No runs in this range.'} />
  const width = 900
  const height = 220
  const pad = { left: 44, right: 10, top: 12, bottom: 26 }
  const totals = data.buckets.map((bucket) => bucket.zone_seconds.reduce((sum, value) => sum + value, 0))
  const max = Math.max(1, ...totals) * 1.08
  const slot = (width - pad.left - pad.right) / data.buckets.length
  const barWidth = Math.max(4, Math.min(34, slot * 0.7))
  const y = (seconds: number) => pad.top + (1 - seconds / max) * (height - pad.top - pad.bottom)
  const focus = hover ?? data.buckets.length - 1
  const focused = data.buckets[focus]!
  const labelEvery = Math.ceil(data.buckets.length / 8)
  const hourTicks = [0, max / 2 / 1.08, max / 1.08]
  return <>
    <div className="zone-settings-line">
      <span>Zones from LTHR <strong>{data.settings.lactate_threshold_hr} bpm</strong> ({data.settings.lactate_threshold_source === 'ATHLETE' ? 'set by you' : "your watch's value"}) · Friel running zones</span>
      {data.runs_with_hr < data.runs && <span className="muted">{data.runs_with_hr} of {data.runs} runs have heart-rate data; the rest need their FIT file (Data Sources).</span>}
    </div>
    <div className="trend-readout">
      <span>{formatDate(focused.start, { day: 'numeric', month: 'short' })} – {formatDate(focused.end, { day: 'numeric', month: 'short' })}</span>
      <strong>{clock(focused.zone_seconds.reduce((sum, value) => sum + value, 0))}</strong>
      <span>{focused.runs} runs{focused.runs_with_hr < focused.runs ? ` (${focused.runs_with_hr} with HR)` : ''}</span>
    </div>
    <ZoneBar zones={zones} seconds={focused.zone_seconds} compact />
    <div className="chart-wrap trend-chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Time in heart-rate zones per 7 days" onMouseLeave={() => setHover(null)}>
        {hourTicks.map((tick) => <g key={tick} className="chart-axis"><line x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} /><text x={pad.left - 8} y={y(tick) + 4} textAnchor="end">{formatNumber(tick / 3600, 1)}h</text></g>)}
        {data.buckets.map((bucket, index) => {
          let base = 0
          const cx = pad.left + slot * index + slot / 2
          return <g key={bucket.start} className={`trend-bucket ${index === focus ? 'focused' : ''}`} tabIndex={0} aria-label={`${bucket.start} to ${bucket.end}: ${zones.map((zone, z) => `Z${zone.zone} ${clock(bucket.zone_seconds[z])}`).join(', ')}`} onMouseEnter={() => setHover(index)} onFocus={() => setHover(index)}>
            <rect className="trend-hit" x={cx - slot / 2} y={pad.top} width={slot} height={height - pad.top - pad.bottom} />
            {zones.map((zone, z) => {
              const value = bucket.zone_seconds[z] ?? 0
              if (!value) return null
              const top = y(base + value)
              const rect = <rect key={zone.zone} className={`zone-fill zone-${zone.zone}`} x={cx - barWidth / 2} y={top} width={barWidth} height={y(base) - top} />
              base += value
              return rect
            })}
            {(index % labelEvery === 0 && data.buckets.length - 1 - index >= labelEvery / 2) || index === data.buckets.length - 1 ? <text className="chart-axis-label" x={cx} y={height - 8} textAnchor="middle">{formatDate(bucket.end, { day: 'numeric', month: 'short' })}</text> : null}
          </g>
        })}
      </svg>
    </div>
    <h3 className="run-analysis-heading">Whole range</h3>
    <ZoneBar zones={zones} seconds={data.total_zone_seconds} />
  </>
}

// ---------------------------------------------------------------------------------------
// Similar runs

export function SimilarRunsPanel({ sessionId, candidates }: { sessionId: number; candidates: Array<{ id: number; label: string }> }): React.JSX.Element {
  const [withId, setWithId] = useState<number | undefined>(undefined)
  const resource = useResource(() => api.similarRuns(sessionId, withId), [sessionId, withId])
  return <Card title="Compare with similar runs" action={<Pill>DERIVED</Pill>}>
    {resource.loading ? <LoadingGrid count={1} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : resource.data && <SimilarRunsView data={resource.data} />}
    <label className="compare-picker"><span>Compare with another run</span>
      <select value={withId ?? ''} onChange={(event) => setWithId(event.target.value ? Number(event.target.value) : undefined)}>
        <option value="">Choose a run…</option>
        {candidates.filter((item) => item.id !== sessionId).map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
      </select>
    </label>
  </Card>
}

function delta(value: number | null, reference: number | null, digits = 0, lowerIsBetter = false): React.JSX.Element | null {
  if (value == null || reference == null) return null
  const diff = value - reference
  if (Math.abs(diff) < Math.pow(10, -digits) / 2) return null
  const better = lowerIsBetter ? diff < 0 : diff > 0
  return <small className={better ? 'chg-up' : 'chg-down'}>{diff > 0 ? '+' : '−'}{formatNumber(Math.abs(diff), digits)}</small>
}

export function SimilarRunsView({ data }: { data: SimilarRuns }): React.JSX.Element {
  const { reference } = data
  if (!reference) return <InlineNotice>No comparison available for this run.</InlineNotice>
  const rows: Array<ComparableRun & { kind: 'this' | 'match' | 'chosen' }> = [
    { ...reference, kind: 'this' },
    ...(data.extra ? [{ ...data.extra, kind: 'chosen' as const }] : []),
    ...data.matches.filter((row) => row.session_id !== data.extra?.session_id).map((row) => ({ ...row, kind: 'match' as const })),
  ]
  const efficiency = [...rows].filter((row) => row.metres_per_beat != null).sort((a, b) => a.date.localeCompare(b.date))
  return <div className="similar-runs">
    <p className="muted">{data.rule} {data.total_matches > data.matches.length ? `Showing the ${data.matches.length} closest of ${data.total_matches}.` : ''}{data.rep_detection === 'LAP_PACE' ? ' Reps were found from alternating fast/slow manual laps.' : ''}</p>
    {!data.matches.length && !data.extra && <InlineNotice>No similar runs yet. Pick any run below to compare side by side.</InlineNotice>}
    {(data.matches.length > 0 || data.extra) && <div className="data-table-scroll"><table className="data-table compare-table">
      <thead><tr><th>Date</th><th>Distance</th><th>Time</th><th>Pace</th><th>GAP</th><th>Avg HR</th><th title="Metres per heartbeat at grade-adjusted pace: higher = more running per beat">m / beat</th><th title="How much speed-per-beat fell from the first to the second half">Drift</th><th>Cadence</th><th>RPE</th></tr></thead>
      <tbody>{rows.map((row) => <tr key={`${row.kind}-${row.session_id}`} className={`compare-${row.kind}`}>
        <td>{formatDate(row.date, { day: 'numeric', month: 'short', year: '2-digit' })}{row.kind === 'this' ? <Pill tone="run">This run</Pill> : row.kind === 'chosen' ? <Pill>Chosen</Pill> : null}</td>
        <td>{row.distance_km != null ? `${formatNumber(row.distance_km, 2)} km` : '—'}</td>
        <td>{clock(row.timer_seconds)}</td>
        <td>{pace(row.pace_seconds_per_km)} {row.kind !== 'this' && delta(row.pace_seconds_per_km, reference.pace_seconds_per_km, 0, true)}</td>
        <td>{pace(row.grade_adjusted_pace_seconds_per_km)}</td>
        <td>{row.average_hr != null ? formatNumber(row.average_hr, 0) : '—'} {row.kind !== 'this' && delta(row.average_hr, reference.average_hr, 0, true)}</td>
        <td><strong>{row.metres_per_beat != null ? formatNumber(row.metres_per_beat, 2) : '—'}</strong> {row.kind !== 'this' && delta(row.metres_per_beat, reference.metres_per_beat, 2)}</td>
        <td>{row.decoupling_percent != null ? `${formatNumber(row.decoupling_percent, 1)}%` : '—'}</td>
        <td>{row.cadence_spm != null ? formatNumber(row.cadence_spm, 0) : '—'}</td>
        <td>{row.rpe ?? '—'}</td>
      </tr>)}</tbody>
    </table></div>}
    {data.mode === 'INTERVALS' && <RepComparison rows={rows} />}
    {efficiency.length >= 3 && <EfficiencyTrend rows={efficiency} referenceId={reference.session_id} />}
    <p className="chart-footnote">Deltas compare each run with this run (green = better). m / beat = metres covered per heartbeat at grade-adjusted pace; drift = drop in speed-per-beat from first to second half (under ~5% is a steady aerobic run).</p>
  </div>
}

function RepComparison({ rows }: { rows: Array<ComparableRun & { kind: string }> }): React.JSX.Element {
  const shown = rows.filter((row) => row.reps.length).slice(0, 5)
  const reps = Math.max(0, ...shown.map((row) => row.reps.length))
  return <div className="data-table-scroll"><table className="data-table rep-table">
    <thead><tr><th>Rep</th>{shown.map((row) => <th key={row.session_id}>{row.kind === 'this' ? 'This run' : formatDate(row.date, { day: 'numeric', month: 'short', year: '2-digit' })}</th>)}</tr></thead>
    <tbody>{Array.from({ length: reps }, (_, index) => <tr key={index}>
      <td>{index + 1}<small>{shown[0]?.reps[index]?.distance_m ? ` · ${formatNumber(shown[0].reps[index]!.distance_m!, 0)} m` : ''}</small></td>
      {shown.map((row) => { const rep = row.reps[index]; return <td key={row.session_id}>{rep ? <><strong>{pace(rep.pace_seconds_per_km)}</strong><small>{clock(rep.timer_seconds)} · {rep.average_hr != null ? `${formatNumber(rep.average_hr, 0)} bpm` : '—'}</small></> : '—'}</td> })}
    </tr>)}</tbody>
  </table></div>
}

function EfficiencyTrend({ rows, referenceId }: { rows: ComparableRun[]; referenceId: number }): React.JSX.Element {
  const width = 900
  const height = 150
  const pad = { left: 44, right: 14, top: 12, bottom: 24 }
  const values = rows.map((row) => row.metres_per_beat!)
  const low = Math.min(...values) - 0.03
  const high = Math.max(...values) + 0.03
  const x = (index: number) => pad.left + (rows.length === 1 ? 0 : index / (rows.length - 1)) * (width - pad.left - pad.right)
  const y = (value: number) => pad.top + (1 - (value - low) / (high - low)) * (height - pad.top - pad.bottom)
  return <div className="chart-wrap efficiency-trend">
    <h3 className="run-analysis-heading">Metres per heartbeat over time</h3>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Running efficiency across similar runs">
      {[low + 0.03, (low + high) / 2, high - 0.03].map((tick) => <g key={tick} className="chart-axis"><line x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} /><text x={pad.left - 6} y={y(tick) + 4} textAnchor="end">{formatNumber(tick, 2)}</text></g>)}
      <polyline className="trend-rolling" points={rows.map((row, index) => `${x(index)},${y(row.metres_per_beat!)}`).join(' ')} />
      {rows.map((row, index) => <g key={row.session_id}>
        <circle className={row.session_id === referenceId ? 'efficiency-dot this' : 'efficiency-dot'} cx={x(index)} cy={y(row.metres_per_beat!)} r={row.session_id === referenceId ? 5 : 3.5}><title>{`${row.date} · ${formatNumber(row.metres_per_beat!, 2)} m/beat · ${pace(row.pace_seconds_per_km)} · ${row.average_hr ?? '—'} bpm`}</title></circle>
        {(index === 0 || index === rows.length - 1 || row.session_id === referenceId) && <text className="chart-axis-label" x={x(index)} y={height - 6} textAnchor={index === 0 ? 'start' : index === rows.length - 1 ? 'end' : 'middle'}>{formatDate(row.date, { day: 'numeric', month: 'short' })}</text>}
      </g>)}
    </svg>
  </div>
}

// ---------------------------------------------------------------------------------------
// Settings

export function HeartRateZoneSettings(): React.JSX.Element {
  const resource = useResource(api.zoneSettings, [])
  return <Card title="Heart-rate zones">
    {resource.loading ? <LoadingGrid count={1} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : resource.data && <ZoneSettingsForm initial={resource.data} onSaved={resource.reload} />}
  </Card>
}

function ZoneSettingsForm({ initial, onSaved }: { initial: ZoneSettings; onSaved: () => void }): React.JSX.Element {
  const [lthr, setLthr] = useState(initial.athlete_lactate_threshold_hr?.toString() ?? '')
  const [maxHr, setMaxHr] = useState(initial.athlete_max_hr?.toString() ?? '')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ tone: 'success' | 'warning'; text: string } | null>(null)
  const watch = initial.watch
  const save = async () => {
    setBusy(true); setMessage(null)
    try {
      await api.saveZoneSettings({ lactate_threshold_hr: lthr ? Number(lthr) : null, max_hr: maxHr ? Number(maxHr) : null })
      setMessage({ tone: 'success', text: 'Heart-rate zones saved. Charts and weekly zones now use them.' })
      onSaved()
    } catch (reason) {
      setMessage({ tone: 'warning', text: reason instanceof Error ? reason.message : 'Unable to save heart-rate zones.' })
    } finally { setBusy(false) }
  }
  return <div className="zone-settings">
    <p className="muted">Zones follow Joe Friel's running zones as a share of lactate-threshold heart rate (LTHR): Z1 &lt;85%, Z2 85–89%, Z3 90–94%, Z4 95–99%, Z5 ≥100%. Leave a field empty to use the value your watch writes into each FIT file{watch ? ` (latest: LTHR ${watch.threshold_hr ?? '—'}, max ${watch.max_hr ?? '—'} bpm, ${formatDate(watch.date, { day: 'numeric', month: 'short' })})` : ''}.</p>
    <div className="form-grid two">
      <Field label="Lactate threshold HR (bpm)" type="number" min="100" max="230" placeholder={watch?.threshold_hr ? `${watch.threshold_hr} from watch` : 'e.g. 176'} value={lthr} onChange={(event) => setLthr(event.target.value)} />
      <Field label="Max HR (bpm) · for reference" type="number" min="100" max="230" placeholder={watch?.max_hr ? `${watch.max_hr} from watch` : 'e.g. 198'} value={maxHr} onChange={(event) => setMaxHr(event.target.value)} />
    </div>
    {(initial.zones ?? []).length > 0 && <table className="data-table zone-table"><thead><tr><th>Zone</th><th>bpm</th><th>Purpose</th></tr></thead><tbody>{initial.zones.map((zone) => <tr key={zone.zone}><td><i className={`zone-swatch zone-${zone.zone}`} />Z{zone.zone}</td><td>{zoneRange(zone)}</td><td>{zone.label}</td></tr>)}</tbody></table>}
    <p className="chart-footnote">In use now: LTHR {initial.lactate_threshold_hr ?? '—'} bpm ({initial.lactate_threshold_source === 'ATHLETE' ? 'set here' : initial.lactate_threshold_source === 'GARMIN_WATCH' ? 'from your watch' : 'not known yet'}). Garmin Connect's own zones are % of max HR and are still shown separately in exports.</p>
    {message && <InlineNotice tone={message.tone}>{message.text}</InlineNotice>}
    <div className="button-row"><Button variant="primary" disabled={busy} onClick={() => void save()}>{busy ? 'Saving…' : 'Save heart-rate zones'}</Button></div>
  </div>
}

// ---------------------------------------------------------------------------------------
// Data Sources: one-time FIT download

export function FitBackfillCard({ available }: { available: boolean }): React.JSX.Element {
  const status = useResource(api.fitBackfillStatus, [])
  const [running, setRunning] = useState(false)
  const [progress, setProgress] = useState<{ done: number; failed: string[]; errors: string[]; missing: number } | null>(null)
  const [stopRequested, setStopRequested] = useState(false)
  const stopRef = useRef(false)
  const start = async () => {
    setRunning(true); setStopRequested(false); stopRef.current = false
    let done = 0
    let failed: string[] = []
    let errors: string[] = []
    let missing = status.data?.missing ?? 0
    try {
      for (let round = 0; round < 200 && !stopRef.current; round += 1) {
        const result = await api.fitBackfill(failed)
        done += result.downloaded
        failed = [...failed, ...result.failed]
        errors = result.errors
        missing = result.missing
        setProgress({ done, failed, errors, missing })
        if (result.errors.length || result.downloaded === 0 || missing - failed.length <= 0) break
      }
    } catch (reason) {
      setProgress({ done, failed, errors: [reason instanceof Error ? reason.message : 'Download stopped.'], missing })
    } finally {
      setRunning(false)
      status.reload()
    }
  }
  const data = status.data
  return <Card title="FIT files" action={<Pill>READ-ONLY ON GARMIN</Pill>}>
    <p>Charts, heart-rate zones, best efforts and lap comparisons use each run's original FIT file. New runs get theirs during sync; older runs can be downloaded once here, a few at a time.</p>
    {status.loading ? <LoadingGrid count={1} /> : status.error ? <ErrorPanel message={status.error.message} onRetry={status.reload} /> : data && <>
      <div className="fit-progress">
        <div className="fit-progress-bar"><span style={{ width: `${data.total ? ((data.total - data.missing) / data.total) * 100 : 0}%` }} /></div>
        <span><strong>{data.total - data.missing}</strong> of {data.total} runs have a FIT file{data.missing ? ` · ${data.missing} missing` : ' · all done'}</span>
      </div>
      {progress && <InlineNotice tone={progress.errors.length || progress.failed.length ? 'warning' : 'success'}>
        Downloaded {progress.done} this time.{progress.failed.length ? ` ${progress.failed.length} could not be read (activity ${progress.failed.slice(0, 5).join(', ')}${progress.failed.length > 5 ? '…' : ''}); try again later.` : ''} {progress.errors.join(' ')}
      </InlineNotice>}
      <div className="button-row">
        {running
          ? <Button variant="ghost" disabled={stopRequested} onClick={() => { stopRef.current = true; setStopRequested(true) }}>{stopRequested ? 'Stopping after this batch…' : `Downloading… ${progress ? `${progress.done} done` : ''} · Stop`}</Button>
          : <Button disabled={!available || !data.missing} onClick={() => void start()}>{data.missing ? `Download ${data.missing} missing FIT files` : 'All FIT files downloaded'}</Button>}
      </div>
    </>}
  </Card>
}
