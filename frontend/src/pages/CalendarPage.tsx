import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useResource } from '../api/hooks'
import { LineChart } from '../components/charts'
import { WeeklyZonesCard } from '../components/performance'
import { RecoveryTable } from '../components/recovery'
import { Button, Card, EmptyState, ErrorPanel, LoadingGrid, PageHeader, Tabs, formatEnum } from '../components/ui'
import { formatDate, formatNumber, formatPace, localIsoDate } from '../lib/format'
import type { CalendarRange, CalendarRun, RunTotals, TrainingTrend, TrendMetric, TrendRange, TrendStats } from '../types'

type View = 'week' | 'month'

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

function iso(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

function parse(day: string): Date {
  const [year = 2000, month = 1, date = 1] = day.split('-').map(Number)
  return new Date(year, month - 1, date)
}

function shift(day: string, days: number): string {
  const date = parse(day)
  date.setDate(date.getDate() + days)
  return iso(date)
}

function mondayOf(day: string): string {
  return shift(day, -((parse(day).getDay() + 6) % 7))
}

function rangeFor(view: View, anchor: string): { start: string; end: string } {
  if (view === 'week') { const start = mondayOf(anchor); return { start, end: shift(start, 6) } }
  const date = parse(anchor)
  return { start: iso(new Date(date.getFullYear(), date.getMonth(), 1)), end: iso(new Date(date.getFullYear(), date.getMonth() + 1, 0)) }
}

function hours(seconds: number | null | undefined): string {
  if (seconds == null) return '—'
  const minutes = Math.round(seconds / 60)
  return minutes >= 60 ? `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m` : `${minutes}m`
}

function km(value: number | null | undefined, digits = 1): string {
  return value == null ? '—' : `${formatNumber(value, digits)} km`
}

function pace(value: number | null | undefined): string {
  return value ? `${formatPace(value)} /km` : '—'
}

function change(current: number, previous: number): { text: string; tone: 'up' | 'down' | 'flat' } | null {
  if (!previous && !current) return null
  if (!previous) return { text: 'new', tone: 'up' }
  const percent = ((current - previous) / previous) * 100
  if (Math.abs(percent) < 1) return { text: '±0%', tone: 'flat' }
  return { text: `${percent > 0 ? '+' : '−'}${formatNumber(Math.abs(percent), 0)}%`, tone: percent > 0 ? 'up' : 'down' }
}

export function CalendarPage(): React.JSX.Element {
  const today = localIsoDate()
  const navigate = useNavigate()
  const [view, setView] = useState<View>('week')
  const [anchor, setAnchor] = useState(today)
  const { start, end } = rangeFor(view, anchor)
  const through = end > today ? today : end
  const resource = useResource(() => api.reviewCalendar(start, through), [start, through])
  const move = (direction: number) => setAnchor(view === 'week' ? shift(anchor, direction * 7) : iso(new Date(parse(anchor).getFullYear(), parse(anchor).getMonth() + direction, 1)))
  const title = view === 'week'
    ? `${formatDate(start, { day: 'numeric', month: 'short' })} – ${formatDate(end, { day: 'numeric', month: 'short', year: 'numeric' })}`
    : parse(start).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
  const open = (id: number) => navigate(`/workouts?session_id=${id}`)

  return <div className="page calendar-page">
    <PageHeader eyebrow="RUNS" title="Calendar" description="Your runs on a calendar, with rolling trends and recovery below." />
    <Card className="calendar-card">
      <div className="calendar-toolbar">
        <div className="calendar-nav">
          <Button variant="ghost" aria-label={`Previous ${view}`} onClick={() => move(-1)}>‹</Button>
          <Button variant="ghost" onClick={() => setAnchor(today)} disabled={today >= start && today <= end}>Today</Button>
          <Button variant="ghost" aria-label={`Next ${view}`} onClick={() => move(1)} disabled={end >= today}>›</Button>
          <h2>{title}</h2>
        </div>
        <Tabs label="Calendar view" value={view} onChange={setView} items={[{ value: 'week', label: 'Week' }, { value: 'month', label: 'Month' }]} />
      </div>
      {resource.loading ? <LoadingGrid count={2} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : resource.data && <>
        <PeriodOverview totals={resource.data.totals} previous={resource.data.previous} label={`${through < end ? 'same days ' : ''}last ${view}`} />
        {view === 'week' ? <WeekGrid data={resource.data} start={start} today={today} onOpen={open} /> : <MonthGrid data={resource.data} start={start} end={end} today={today} onOpen={open} />}
      </>}
    </Card>
    <TrendSection today={today} />
    <WeeklyZonesCard today={today} />
    <RecoverySection today={today} />
  </div>
}

function PeriodOverview({ totals, previous, label }: { totals: RunTotals; previous: RunTotals; label: string }): React.JSX.Element {
  const items: Array<[string, string, ReturnType<typeof change>]> = [
    ['Distance', km(totals.km), change(totals.km, previous.km)],
    ['Time', hours(totals.seconds), change(totals.seconds, previous.seconds)],
    ['Runs', String(totals.runs), change(totals.runs, previous.runs)],
    ['Avg pace', pace(totals.average_pace_seconds_per_km), null],
    ['Elevation', `${formatNumber(totals.elevation_m, 0)} m`, change(totals.elevation_m, previous.elevation_m)],
    ['Longest', km(totals.longest_km), null],
  ]
  return <div className="period-overview">{items.map(([name, value, delta]) => <div key={name}>
    <span>{name}</span><strong>{value}</strong>
    {delta ? <small className={`chg-${delta.tone}`}>{delta.text} vs {label}</small> : <small>&nbsp;</small>}
  </div>)}</div>
}

function minutesOf(time: string): number {
  const [hour = 0, minute = 0] = time.split(':').map(Number)
  return hour * 60 + minute
}

function WeekGrid({ data, start, today, onOpen }: { data: CalendarRange; start: string; today: string; onOpen: (id: number) => void }): React.JSX.Element {
  const days = Array.from({ length: 7 }, (_, index) => shift(start, index))
  const runs = days.flatMap((day) => data.days[day]?.runs ?? [])
  const timed = runs.filter((run) => run.start_time)
  const starts = timed.map((run) => Math.floor(minutesOf(run.start_time!) / 60))
  const ends = timed.map((run) => Math.ceil((minutesOf(run.start_time!) + run.duration_minutes) / 60))
  let first = timed.length ? Math.max(0, Math.min(...starts) - 1) : 6
  let last = timed.length ? Math.min(24, Math.max(...ends) + 1) : 12
  while (last - first < 6) { if (first > 0) first -= 1; if (last - first < 6 && last < 24) last += 1 }
  const hourHeight = 48
  const untimed = days.some((day) => (data.days[day]?.runs ?? []).some((run) => !run.start_time))
  return <div className="week-grid" role="grid" aria-label="Runs this week">
    <div className="week-header">
      <span />
      {days.map((day, index) => <div key={day} className={day === today ? 'today' : ''}>
        <span>{WEEKDAYS[index]}</span><strong>{Number(day.slice(8))}</strong>
        <small>{data.days[day] ? km(data.days[day].km) : ''}</small>
      </div>)}
    </div>
    {untimed && <div className="week-allday"><span>all-day</span>{days.map((day) => <div key={day}>{(data.days[day]?.runs ?? []).filter((run) => !run.start_time).map((run) => <RunBlock key={run.id} run={run} onOpen={onOpen} compact />)}</div>)}</div>}
    <div className="week-body" style={{ height: (last - first) * hourHeight }}>
      <div className="week-hours">{Array.from({ length: last - first }, (_, index) => <span key={index} style={{ top: index * hourHeight }}>{String(first + index).padStart(2, '0')}:00</span>)}</div>
      {days.map((day) => <div key={day} className={`week-day ${day === today ? 'today' : ''} ${day > today ? 'future' : ''}`}>
        {Array.from({ length: last - first }, (_, index) => <i key={index} style={{ top: index * hourHeight }} />)}
        {(data.days[day]?.runs ?? []).filter((run) => run.start_time).map((run) => {
          const top = ((minutesOf(run.start_time!) - first * 60) / 60) * hourHeight
          const height = Math.max(54, (run.duration_minutes / 60) * hourHeight - 2)
          return <RunBlock key={run.id} run={run} onOpen={onOpen} style={{ top, height }} />
        })}
      </div>)}
    </div>
  </div>
}

function RunBlock({ run, onOpen, style, compact = false }: { run: CalendarRun; onOpen: (id: number) => void; style?: React.CSSProperties; compact?: boolean }): React.JSX.Element {
  const tone = run.session_type === 'QUALITY' || run.session_type === 'RACE' ? 'quality' : run.session_type === 'LONG_RUN' ? 'long' : 'easy'
  return <button type="button" className={`run-block ${tone} ${compact ? 'compact' : ''}`} style={style} onClick={() => onOpen(run.id)} title={`${run.title} · ${km(run.distance_km, 2)} · ${pace(run.average_pace_seconds_per_km)}`}>
    <strong>{km(run.distance_km)}</strong>
    <span>{run.start_time ? `${run.start_time} · ` : ''}{run.session_type !== 'UNCLASSIFIED' ? formatEnum(run.session_type) : run.title}</span>
    {!compact && <span>{pace(run.average_pace_seconds_per_km)}{run.strides ? ` · ${run.strides} strides` : ''}</span>}
  </button>
}

function MonthGrid({ data, start, end, today, onOpen }: { data: CalendarRange; start: string; end: string; today: string; onOpen: (id: number) => void }): React.JSX.Element {
  const gridStart = mondayOf(start)
  const weeks: string[][] = []
  for (let monday = gridStart; monday <= end; monday = shift(monday, 7)) weeks.push(Array.from({ length: 7 }, (_, index) => shift(monday, index)))
  return <div className="month-grid2" role="grid" aria-label="Runs this month">
    <div className="month-row head">{WEEKDAYS.map((day) => <span key={day}>{day}</span>)}<span>Week</span></div>
    {weeks.map((week) => {
      const weekKm = week.reduce((sum, day) => sum + (day >= start && day <= end ? data.days[day]?.km ?? 0 : 0), 0)
      const weekSeconds = week.reduce((sum, day) => sum + (day >= start && day <= end ? data.days[day]?.seconds ?? 0 : 0), 0)
      return <div className="month-row" key={week[0]}>
        {week.map((day) => <div key={day} className={`month-cell ${day < start || day > end ? 'outside' : ''} ${day === today ? 'today' : ''} ${day > today ? 'future' : ''}`}>
          <span className="month-date">{Number(day.slice(8))}</span>
          {day >= start && day <= end && (data.days[day]?.runs ?? []).map((run) => <RunBlock key={run.id} run={run} onOpen={onOpen} compact />)}
        </div>)}
        <div className="month-week-total"><strong>{weekKm ? km(weekKm) : '—'}</strong><small>{weekSeconds ? hours(weekSeconds) : ''}</small></div>
      </div>
    })}
  </div>
}

const RANGE_LABELS: Record<TrendRange, string> = { '7d': 'Last 7 days', '1m': 'Last 30 days', '3m': 'Last 3 months', '1y': 'Last 12 months' }
const METRICS: Record<TrendMetric, { label: string; format: (value: number) => string; short: (value: number) => string }> = {
  km: { label: 'Distance', format: (value) => km(value), short: (value) => formatNumber(value, value >= 100 ? 0 : 1) },
  seconds: { label: 'Time', format: (value) => hours(value), short: (value) => `${formatNumber(value / 3600, 1)}h` },
  elevation_m: { label: 'Elevation', format: (value) => `${formatNumber(value, 0)} m`, short: (value) => formatNumber(value, 0) },
  runs: { label: 'Runs', format: (value) => formatNumber(value, value % 1 ? 1 : 0), short: (value) => formatNumber(value, value % 1 ? 1 : 0) },
}

function TrendSection({ today }: { today: string }): React.JSX.Element {
  const [range, setRange] = useState<TrendRange>('1m')
  const [metric, setMetric] = useState<TrendMetric>('km')
  const resource = useResource(() => api.reviewTrend(range, today), [range, today])
  return <Card className="trend-card">
    <div className="trend-heading">
      <div><span className="eyebrow">TRENDS</span><h2>{RANGE_LABELS[range]}</h2><p className="muted">Rolling windows ending today — not calendar weeks or months.</p></div>
      <div className="trend-controls">
        <Tabs label="Trend range" value={range} onChange={setRange} items={[{ value: '7d', label: '7D' }, { value: '1m', label: '1M' }, { value: '3m', label: '3M' }, { value: '1y', label: '1Y' }]} />
        <Tabs label="Trend metric" value={metric} onChange={setMetric} items={(Object.keys(METRICS) as TrendMetric[]).map((key) => ({ value: key, label: METRICS[key].label }))} />
      </div>
    </div>
    {resource.loading ? <LoadingGrid count={1} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : resource.data && <>
      <TrendSummary trend={resource.data} />
      <TrendChart trend={resource.data} metric={metric} />
    </>}
  </Card>
}

function TrendSummary({ trend }: { trend: TrainingTrend }): React.JSX.Element {
  const { current, previous } = trend
  const delta = change(current.km, previous.km)
  return <div className="trend-summary">
    <div><span>Distance</span><strong>{km(current.km)}</strong>{delta && <small className={`chg-${delta.tone}`}>{delta.text} vs previous {current.days} days ({km(previous.km)})</small>}</div>
    <div><span>Per week</span><strong>{km(current.km_per_week)}</strong><small>previous {km(previous.km_per_week)}</small></div>
    <div><span>Time</span><strong>{hours(current.seconds)}</strong><small>{current.runs} runs</small></div>
    <div><span>Avg pace</span><strong>{pace(current.average_pace_seconds_per_km)}</strong><small>longest {km(current.longest_km)}</small></div>
    <div><span>Quality · long</span><strong>{current.quality_runs} · {current.long_runs}</strong><small>runs tagged Quality/Race · Long</small></div>
  </div>
}

function TrendChart({ trend, metric }: { trend: TrainingTrend; metric: TrendMetric }): React.JSX.Element {
  const [hover, setHover] = useState<number | null>(null)
  const width = 900
  const height = 250
  const pad = { left: 46, right: 50, top: 14, bottom: 28 }
  const rollingKey = `rolling_${metric}` as const
  const values = trend.series.map((bucket) => bucket[metric])
  const rolling = trend.series.map((bucket) => bucket[rollingKey])
  const shared = trend.bucket_days !== 1 // weekly bars and the 4-week average are the same unit
  const barMax = Math.max(1e-6, ...values, ...(shared ? rolling : [])) * 1.1
  const lineMax = shared ? barMax : Math.max(1e-6, ...rolling) * 1.1
  const slot = (width - pad.left - pad.right) / trend.series.length
  const barWidth = Math.max(3, Math.min(30, slot * 0.68))
  const plotHeight = height - pad.top - pad.bottom
  const yBar = (value: number) => pad.top + (1 - value / barMax) * plotHeight
  const yLine = (value: number) => pad.top + (1 - value / lineMax) * plotHeight
  const x = (index: number) => pad.left + slot * index + slot / 2
  const format = METRICS[metric]
  const labelEvery = Math.ceil(trend.series.length / 8)
  const per = trend.bucket_days === 1 ? 'day' : '7 days'
  const bucketLabel = (index: number) => {
    const bucket = trend.series[index]!
    return trend.bucket_days === 1
      ? formatDate(bucket.start, { weekday: 'short', day: 'numeric', month: 'short' })
      : `${formatDate(bucket.start, { day: 'numeric', month: 'short' })} – ${formatDate(bucket.end, { day: 'numeric', month: 'short' })}`
  }
  if (!values.some((value) => value > 0)) return <EmptyState icon="activity" title="No runs in this window" message="Sync Garmin to fill the trend." />
  const focus = hover ?? trend.series.length - 1
  const focused = trend.series[focus]!
  return <div className="chart-wrap trend-chart">
    <div className="trend-readout" aria-live="polite">
      <span>{bucketLabel(focus)}</span>
      <strong>{format.format(focused[metric])}</strong>
      <span className="trend-readout-rolling"><i />{trend.rolling_label}: {format.format(focused[rollingKey])}</span>
    </div>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${format.label} trend`} onMouseLeave={() => setHover(null)}>
      {[0, 0.5, 1].map((ratio) => <g key={ratio} className="chart-axis">
        <line x1={pad.left} x2={width - pad.right} y1={pad.top + (1 - ratio) * plotHeight} y2={pad.top + (1 - ratio) * plotHeight} />
        <text x={pad.left - 8} y={pad.top + (1 - ratio) * plotHeight + 4} textAnchor="end">{format.short((barMax / 1.1) * ratio)}</text>
 {!shared && <text className="trend-axis-rolling" x={width - pad.right + 8} y={pad.top + (1 - ratio) * plotHeight + 4} textAnchor="start">{format.short((lineMax / 1.1) * ratio)}</text>}
      </g>)}
      {trend.series.map((bucket, index) => {
        const value = bucket[metric]
        const description = `${bucketLabel(index)}: ${format.format(value)}; ${trend.rolling_label.toLowerCase()} ${format.format(bucket[rollingKey])}`
        return <g key={bucket.start} className={`trend-bucket ${index === focus ? 'focused' : ''}`} tabIndex={0} aria-label={description} onMouseEnter={() => setHover(index)} onFocus={() => setHover(index)}>
          <rect className="trend-hit" x={x(index) - slot / 2} y={pad.top} width={slot} height={plotHeight} />
          {value > 0 && <rect className="trend-bar" x={x(index) - barWidth / 2} y={yBar(value)} width={barWidth} height={pad.top + plotHeight - yBar(value)} rx="3" />}
          {((index % labelEvery === 0 && trend.series.length - 1 - index >= labelEvery / 2) || index === trend.series.length - 1) && <text className="chart-axis-label" x={x(index)} y={height - 8} textAnchor="middle">{formatDate(trend.bucket_days === 1 ? bucket.start : bucket.end, { day: 'numeric', month: 'short' })}</text>}
        </g>
      })}
      <polyline className="trend-rolling" points={rolling.map((value, index) => `${x(index)},${yLine(value)}`).join(' ')} />
      <circle className="trend-rolling-dot" cx={x(focus)} cy={yLine(rolling[focus] ?? 0)} r="4" />
    </svg>
    <div className="chart-legend"><span><i className="legend-bar" />{format.label} per {per}{shared ? '' : ' (left axis)'}</span><span><i className="legend-rolling" />{trend.rolling_label}{shared ? '' : ' (right axis)'}</span></div>
  </div>
}

function RecoverySection({ today }: { today: string }): React.JSX.Element {
  const [days, setDays] = useState<'30' | '90' | '180'>('30')
  const [showTable, setShowTable] = useState(false)
  const resource = useResource(() => api.recoveryTrend(today, Number(days)), [today, days])
  const rows = useMemo(() => resource.data?.days ?? [], [resource.data])
  const rhr = rows.filter((row) => row.resting_hr != null).map((row) => ({ date: row.date, value: row.resting_hr!, secondary: row.resting_hr_7d }))
  const hrv = rows.filter((row) => row.hrv_last_night != null).map((row) => ({ date: row.date, value: row.hrv_last_night!, secondary: row.hrv_7d }))
  return <Card className="trend-card">
    <div className="trend-heading">
      <div><span className="eyebrow">RECOVERY</span><h2>Resting HR, HRV and sleep</h2><p className="muted">From Garmin, by the morning you woke up.</p></div>
      <Tabs label="Recovery range" value={days} onChange={setDays} items={[{ value: '30', label: '30D' }, { value: '90', label: '90D' }, { value: '180', label: '180D' }]} />
    </div>
    {resource.loading ? <LoadingGrid count={2} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : resource.data && (rows.some((row) => row.resting_hr != null || row.hrv_last_night != null) ? <>
      <div className="trend-stats">
        <TrendTile label="Resting HR" unit=" bpm" stats={resource.data.summary.resting_hr} lowerIsCalmer />
        <TrendTile label="Overnight HRV" unit=" ms" stats={resource.data.summary.hrv_last_night} />
        <TrendTile label="Sleep" stats={resource.data.summary.sleep_seconds} format={hours} />
        <TrendTile label="Sleep score" stats={resource.data.summary.sleep_score} />
      </div>
      <div className="trend-charts">
        <div><h3 className="run-analysis-heading">Resting heart rate</h3><LineChart data={rhr} label="Resting HR (bpm)" secondaryLabel="7-day average" formatValue={(bpm) => `${formatNumber(bpm, 0)} bpm`} /></div>
        <div><h3 className="run-analysis-heading">Overnight HRV</h3><LineChart data={hrv} label="HRV (ms)" secondaryLabel="7-day average" formatValue={(ms) => `${formatNumber(ms, 0)} ms`} /></div>
      </div>
      <Button variant="ghost" icon="chevron" onClick={() => setShowTable((value) => !value)}>{showTable ? 'Hide daily table' : 'Show daily table'}</Button>
      {showTable && <><RecoveryTable rows={[...rows].reverse()} /><p className="chart-footnote">7-day averages include only days with data. Baseline is Garmin's balanced HRV range.</p></>}
    </> : <EmptyState icon="heart" title="No recovery data yet" message="Sync Garmin to fill resting heart rate, HRV and sleep." />)}
  </Card>
}

function TrendTile({ label, stats, unit = '', format, lowerIsCalmer = false }: { label: string; stats: TrendStats; unit?: string; format?: (value: number) => string; lowerIsCalmer?: boolean }): React.JSX.Element {
  const show = (number: number | null) => number == null ? '—' : format ? format(number) : `${formatNumber(number, 0)}${unit}`
  const delta = stats.latest != null && stats.average != null ? stats.latest - stats.average : null
  return <div className="trend-tile">
    <span>{label}</span>
    <strong>{show(stats.latest)}</strong>
    <small>{stats.latest_date ? `latest · ${formatDate(stats.latest_date, { day: 'numeric', month: 'short' })}` : 'no data'}</small>
    <dl>
      <div><dt>Average</dt><dd>{show(stats.average)}</dd></div>
      <div><dt>Range</dt><dd>{stats.min != null && stats.max != null ? `${show(stats.min)} – ${show(stats.max)}` : '—'}</dd></div>
      {delta != null && !format && <div><dt>Latest vs avg</dt><dd className={Math.abs(delta) >= 1 ? (delta > 0) === lowerIsCalmer ? 'delta-up' : 'delta-down' : ''}>{delta > 0 ? '+' : delta < 0 ? '−' : '±'}{formatNumber(Math.abs(delta), 1)}{unit}</dd></div>}
    </dl>
  </div>
}

