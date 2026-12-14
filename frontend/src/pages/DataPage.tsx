import { useState } from 'react'
import { api, ApiError } from '../api/client'
import { useResource } from '../api/hooks'
import { Button, Card, EmptyState, ErrorPanel, Field, InlineNotice, LoadingGrid, PageHeader, Pill, formatEnum } from '../components/ui'
import { formatNumber } from '../lib/format'
import type { GarminDailyMetric, GarminSyncRun } from '../types'
import { FitBackfillCard } from '../components/performance'

function reading(day: GarminDailyMetric, section: string, value: number | null, field: string, digits = 0): string {
  const state = day.sections[section]
  if (value == null) return '—'
  return `${formatNumber(value, digits)}${(state?.status !== 'AVAILABLE' || state.missing_fields?.includes(field)) ? ' *' : ''}`
}

export function DataPage(): React.JSX.Element {
  const resource = useResource(api.garminStatus, [])
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<GarminSyncRun | null>(null)
  const [error, setError] = useState<string | null>(null)
  const sync = async () => {
    setBusy(true); setError(null); setResult(null)
    try {
      setResult(await api.syncGarmin({ ...(start ? { start } : {}), ...(end ? { end } : {}) }))
      resource.reload()
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Unable to sync Garmin.')
      resource.reload()
    } finally { setBusy(false) }
  }
  const data = resource.data
  return <div className="page data-page">
    <PageHeader eyebrow="DATA LAYER" title="Data Sources" description="Garmin runs, FIT laps and daily health observations, stored locally on this Mac." />
    <Card title="Garmin MCP">
      <p>Sync the last 28 days, or select up to 31 days to backfill. Repeated syncs update the same activities and preserve your RPE, feedback and plan links.</p>
      <div className="form-grid three"><Field label="From · optional" type="date" max={end || data?.today} value={start} onChange={(event) => setStart(event.target.value)} /><Field label="To · optional" type="date" min={start} max={data?.today} value={end} onChange={(event) => setEnd(event.target.value)} /><div className="button-row"><Button disabled={busy || !data?.available} onClick={() => void sync()}>{busy ? 'Syncing Garmin…' : 'Sync Garmin'}</Button></div></div>
      {data && !data.available && <InlineNotice tone="warning">Garmin MCP is unavailable. Configure and authenticate the local server on the backend.</InlineNotice>}
      {error && <InlineNotice tone="warning">{error}</InlineNotice>}
      {result && <InlineNotice tone={result.status === 'SUCCESS' ? 'success' : 'warning'} title={formatEnum(result.status)}>{result.counts.activities ?? 0} activities checked · {result.counts.new_activities ?? 0} new source records · {result.counts.matched_existing ?? 0} existing workouts matched · {result.counts.days ?? 0} days received. {result.counts.days_missing ? `${result.counts.days_missing} days had no daily observations. ` : ''}{result.counts.details_deferred ? `${result.counts.details_deferred} activity details are pending; sync again to continue. ` : ''}{result.errors.join(' ')}</InlineNotice>}
    </Card>
    <FitBackfillCard available={Boolean(data?.available)} />
    {resource.loading ? <LoadingGrid count={2} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : data && <>
      <Card title="Local coverage"><div className="form-grid three"><div><span className="field-label">Running activities</span><strong>{data.activity_count}</strong><p>{data.first_activity_date ?? '—'} → {data.last_activity_date ?? '—'}</p></div><div><span className="field-label">Days with observations</span><strong>{data.daily_count}</strong><p>Calendar dates from Garmin · {data.timezone}</p></div><div><span className="field-label">Manual evidence</span><p>RPE and feedback stay in Workout Log. Missing values remain unknown.</p></div></div></Card>
      <Card title="Recent daily observations">
        <p className="muted">Source readings only. * means an older reading was retained because the latest request returned no usable data. — means unknown.</p>
        {data.days.length ? <div className="data-table-scroll"><table className="data-table"><thead><tr><th>Date</th><th>Sleep h</th><th>Sleep score</th><th>RHR bpm</th><th>HRV ms</th><th>Stress</th><th>Body Battery min–max</th><th>Steps</th></tr></thead><tbody>{data.days.map((day) => <tr key={day.date}><th>{day.date}</th><td>{reading(day, 'sleep', day.sleep_seconds == null ? null : day.sleep_seconds / 3600, 'sleep_seconds', 1)}</td><td>{reading(day, 'sleep', day.sleep_score, 'sleep_score')}</td><td>{reading(day, 'summary', day.resting_hr, 'resting_hr')}</td><td>{reading(day, 'hrv', day.hrv_last_night, 'hrv_last_night')}</td><td>{reading(day, 'summary', day.stress_average, 'stress_average')}</td><td>{reading(day, 'summary', day.body_battery_min, 'body_battery_min')}–{reading(day, 'summary', day.body_battery_max, 'body_battery_max')}</td><td>{reading(day, 'summary', day.steps, 'steps')}</td></tr>)}</tbody></table></div> : <EmptyState title="No Garmin daily data yet" message="Sync Garmin to save sleep, resting heart rate, HRV and daily summaries locally." />}
      </Card>
      <Card title="Sync history">{data.runs.length ? <div className="stack-form">{data.runs.map((run) => <div key={run.id}><Pill tone={run.status === 'SUCCESS' ? 'good' : 'moderate'}>{formatEnum(run.status)}</Pill> <strong>{run.start_date} → {run.end_date}</strong><p className="muted">{run.started_at} · {run.counts.activities ?? 0} activities · {run.counts.days ?? 0} days received{run.counts.details_deferred ? ` · ${run.counts.details_deferred} details pending` : ''}{run.counts.days_missing ? ` · ${run.counts.days_missing} days missing` : ''}</p>{run.errors.map((message, i) => <p key={i}>{message}</p>)}</div>)}</div> : <p>No sync has run yet.</p>}</Card>
    </>}
  </div>
}
