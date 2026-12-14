import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { useResource } from '../api/hooks'
import { clock } from '../components/performance'
import { Card, EmptyState, ErrorPanel, LoadingGrid, PageHeader } from '../components/ui'
import { formatDate, formatNumber, formatPace, localIsoDate } from '../lib/format'
import type { BestEffort, RecordDistance } from '../types'

export function RecordsPage(): React.JSX.Element {
  const today = localIsoDate()
  const resource = useResource(() => api.reviewRecords(today), [today])
  const [open, setOpen] = useState<string | null>(null)
  return <div className="page records-page">
    <PageHeader eyebrow="RUNS" title="Personal records" description="Your fastest stretch of each distance inside any run, measured on the watch's own distance (the way Garmin and Strava show best efforts)." />
    {resource.loading ? <LoadingGrid count={3} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : resource.data && (resource.data.distances.length ? <>
      {resource.data.runs_with_data < resource.data.runs && <p className="muted records-coverage">Based on {resource.data.runs_with_data} of {resource.data.runs} runs. The rest need their FIT file: Data Sources → Download missing FIT files.</p>}
      <Card className="records-card">
        <div className="data-table-scroll"><table className="data-table records-table">
          <thead><tr><th>Distance</th><th>All-time best</th><th>Last 12 months</th><th>Last 90 days</th><th>Efforts</th></tr></thead>
          <tbody>{resource.data.distances.map((row) => <Fragment key={row.name}>
            <tr className={open === row.name ? 'open' : ''} onClick={() => setOpen(open === row.name ? null : row.name)}>
              <th scope="row"><button type="button" className="records-toggle" aria-expanded={open === row.name}><span aria-hidden="true">›</span>{row.name}</button></th>
              <td><Effort effort={row.all_time} highlight /></td>
              <td><Effort effort={row.last_365_days} /></td>
              <td><Effort effort={row.last_90_days} /></td>
              <td>{row.efforts}</td>
            </tr>
            {open === row.name && <tr className="records-detail"><td colSpan={5}><RecordDetail row={row} /></td></tr>}
          </Fragment>)}</tbody>
        </table></div>
      </Card>
      <p className="chart-footnote">A best effort is the fastest continuous stretch of that distance inside one run, so a 10 km run also has a 5K and a 1K effort. Stretches containing an impossible GPS jump are skipped.</p>
    </> : <EmptyState icon="target" title="No best efforts yet" message="Best efforts come from FIT files. Download them under Data Sources, or use Sync with Garmin FIT on a run." />)}
  </div>
}

function Effort({ effort, highlight = false }: { effort: BestEffort | null; highlight?: boolean }): React.JSX.Element {
  if (!effort) return <span className="muted">—</span>
  return <span className={`effort ${highlight ? 'best' : ''}`}>
    <strong>{clock(effort.seconds)}</strong>
    <small>{formatPace(effort.pace_seconds_per_km)} /km · <Link to={`/workouts?session_id=${effort.session_id}`} onClick={(event) => event.stopPropagation()}>{formatDate(effort.date, { day: 'numeric', month: 'short', year: 'numeric' })}</Link></small>
  </span>
}

function RecordDetail({ row }: { row: RecordDistance }): React.JSX.Element {
  return <div className="record-detail">
    <div>
      <h3 className="run-analysis-heading">Top {row.top.length}</h3>
      <ol className="record-top">{row.top.map((effort) => <li key={`${effort.session_id}-${effort.seconds}`}>
        <strong>{clock(effort.seconds)}</strong>
        <span>{formatPace(effort.pace_seconds_per_km)} /km{effort.average_hr ? ` · ${formatNumber(effort.average_hr, 0)} bpm` : ''}</span>
        <Link to={`/workouts?session_id=${effort.session_id}`}>{formatDate(effort.date, { day: 'numeric', month: 'short', year: 'numeric' })} · {effort.title}</Link>
        {effort.start_km != null && <small>from km {formatNumber(effort.start_km, 2)}</small>}
      </li>)}</ol>
    </div>
    {row.history.length >= 2 && <Progression row={row} />}
  </div>
}

function Progression({ row }: { row: RecordDistance }): React.JSX.Element {
  const width = 640
  const height = 200
  const pad = { left: 52, right: 14, top: 12, bottom: 26 }
  const times = row.history.map((item) => new Date(`${item.date}T00:00:00`).getTime())
  const t0 = Math.min(...times)
  const t1 = Math.max(...times, t0 + 86_400_000)
  const seconds = row.history.map((item) => item.seconds)
  const low = Math.min(...seconds) * 0.98
  const high = Math.max(...seconds) * 1.02
  const x = (time: number) => pad.left + ((time - t0) / (t1 - t0)) * (width - pad.left - pad.right)
  // Faster (lower) times plot higher, like a pace chart.
  const y = (value: number) => pad.top + ((value - low) / (high - low)) * (height - pad.top - pad.bottom)
  const dateFormat: Intl.DateTimeFormatOptions = t1 - t0 < 90 * 86_400_000 ? { day: 'numeric', month: 'short' } : { month: 'short', year: 'numeric' }
  let best = Infinity
  const frontier: string[] = []
  row.history.forEach((item, index) => {
    if (item.seconds < best) { best = item.seconds }
    frontier.push(`${x(times[index]!)},${y(best)}`)
  })
  return <div className="chart-wrap record-progression">
    <h3 className="run-analysis-heading">Every {row.name} effort · line = best so far</h3>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${row.name} efforts over time`}>
      {[low / 0.98, (low + high) / 2, high / 1.02].map((tick) => <g key={tick} className="chart-axis"><line x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} /><text x={pad.left - 6} y={y(tick) + 4} textAnchor="end">{clock(tick)}</text></g>)}
      <polyline className="trend-rolling" points={frontier.join(' ')} />
      {row.history.map((item, index) => <circle key={`${item.session_id}-${index}`} className="efficiency-dot" cx={x(times[index]!)} cy={y(item.seconds)} r="3.5"><title>{`${item.date} · ${clock(item.seconds)}`}</title></circle>)}
      <text className="chart-axis-label" x={pad.left} y={height - 6}>{formatDate(row.history[0]!.date, dateFormat)}</text>
      <text className="chart-axis-label" x={width - pad.right} y={height - 6} textAnchor="end">{formatDate(row.history.at(-1)!.date, dateFormat)}</text>
    </svg>
  </div>
}
