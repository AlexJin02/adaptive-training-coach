import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import { useResource } from '../api/hooks'
import { RecoveryCard, RunOverview } from '../components/garmin'
import { HandoffExport } from '../components/handoff'
import { NightDetail } from '../components/recovery'
import { Button, Card, ErrorPanel, InlineNotice, LoadingGrid, Modal, PageHeader, Pill, formatEnum } from '../components/ui'
import { addDays, formatLongDate, localIsoDate } from '../lib/format'
import type { GarminActivity, GarminSyncRun, TodaySession } from '../types'
import { GarminRunReview } from './WorkoutLogPage'

export function TodayPage(): React.JSX.Element {
  const navigate = useNavigate()
  const today = localIsoDate()
  const resource = useResource(() => api.today(today), [today])
  const [reviewing, setReviewing] = useState<GarminActivity | null>(null)
  const [exporting, setExporting] = useState(false)
  const [nightOpen, setNightOpen] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [syncResult, setSyncResult] = useState<{ tone: 'success' | 'warning'; text: string } | null>(null)
  const data = resource.data
  const sessions = data?.sessions ?? []

  const sync = async () => {
    setSyncing(true); setSyncResult(null)
    try {
      // Recent days only: today's run, last night's sleep and anything that uploaded late.
      const result = await api.syncGarmin({ start: localIsoDate(addDays(new Date(), -2)), end: today })
      setSyncResult({ tone: result.status === 'SUCCESS' ? 'success' : 'warning', text: syncSummary(result) })
      resource.reload()
    } catch (reason) {
      setSyncResult({ tone: 'warning', text: reason instanceof ApiError ? reason.message : 'Unable to sync Garmin.' })
    } finally { setSyncing(false) }
  }

  const reviewed = () => { setReviewing(null); resource.reload() }
  const lastSync = data?.garmin.last_sync

  return <div className="page todays-training-page">
    <PageHeader eyebrow="HOME" title="Today's Training" description={formatLongDate(today)} actions={<><Button variant="ghost" icon="download" onClick={() => setExporting(true)}>Export for ChatGPT</Button><Button icon="refresh" disabled={syncing || data?.garmin.available === false} onClick={() => void sync()}>{syncing ? 'Syncing Garmin…' : 'Sync Garmin'}</Button></>} />
    {data?.garmin.available === false && <InlineNotice tone="warning" title="Garmin MCP unavailable">Configure the authenticated Garmin MCP server on the backend to sync runs and recovery.</InlineNotice>}
    {syncResult && <InlineNotice tone={syncResult.tone}>{syncResult.text}</InlineNotice>}
    {resource.loading ? <LoadingGrid count={2} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : data && <div className="today-layout">
      <section className="today-training-column" aria-label="Training">
        {sessions.length ? sessions.map((session) => <TodaySessionCard key={session.id} session={session} onReview={setReviewing} onOpen={() => navigate(`/workouts?session_id=${encodeURIComponent(String(session.id))}`)} />) : <Card className="today-rest-card"><span className="eyebrow">NO TRAINING YET</span><h2>No run yet today.</h2><p>Runs appear here after a Garmin sync.</p></Card>}
        {data.unlinked_garmin_runs.map((run) => <Card key={run.id} className="today-session-card needs-review"><div className="today-card-heading"><span>GARMIN RUN</span><Pill tone="moderate">NEEDS REVIEW</Pill></div><h2>{run.title}</h2><p className="muted">{run.link_status === 'NEEDS_MATCH' ? 'Choose which existing workout this Garmin activity belongs to.' : 'Garmin did not supply enough data to create the workout automatically.'}</p><Button onClick={() => setReviewing(run)}>Complete review</Button></Card>)}
      </section>
      <section className="today-recovery-column" aria-label="Recovery">
        <RecoveryCard recovery={data.recovery} onOpen={() => setNightOpen(true)} />
        <p className="today-sync-meta">{lastSync ? `Last Garmin sync ${formatEnum(lastSync.status).toLowerCase()} · ${new Date(lastSync.completed_at ?? lastSync.started_at).toLocaleString()}` : 'Garmin has not been synced yet.'}</p>
      </section>
    </div>}
    <Modal open={nightOpen} title="Sleep & recovery" onClose={() => setNightOpen(false)} wide>{nightOpen && <NightDetail date={today} />}</Modal>
    <Modal open={exporting} title="Export for ChatGPT" onClose={() => setExporting(false)} wide>{exporting && <HandoffExport initialDate={today} load={api.dailyHandoff} filename={(day) => `garmin-handoff-${day}.md`} />}</Modal>
    <Modal open={Boolean(reviewing)} title="Post-Run Review" onClose={() => setReviewing(null)} wide>{reviewing && <GarminRunReview run={reviewing} onSaved={reviewed} />}</Modal>
  </div>
}

function TodaySessionCard({ session, onReview, onOpen }: { session: TodaySession; onReview: (run: GarminActivity) => void; onOpen: () => void }): React.JSX.Element {
  const review = session.garmin_review
  return <Card className="today-session-card run">
    <div className="today-card-heading">
      <span>{session.start_time ? `${session.start_time} · ` : ''}RUN</span>
      <div className="button-row">{session.objective_source === 'GARMIN' && <Pill tone="run">GARMIN</Pill>}{review ? <Pill tone="moderate">NEEDS REVIEW</Pill> : <Pill tone="good">COMPLETED</Pill>}</div>
    </div>
    <div className="today-session-heading"><span>{formatEnum(session.session_type)}</span><h2>{session.title ?? formatEnum(session.session_type)}</h2></div>
    <RunOverview session={session} />
    {(session.rpe != null || session.subjective_feedback_text) && <div className="today-subjective"><strong>{session.rpe != null ? `RPE ${session.rpe}` : 'Feel'}</strong>{session.subjective_feedback_text && <p>{session.subjective_feedback_text}</p>}</div>}
    <div className="button-row">{review && <Button onClick={() => onReview(review)}>Add run type / RPE</Button>}<Button variant="ghost" icon="chevron" onClick={onOpen}>Full data &amp; laps</Button></div>
  </Card>
}

function syncSummary(result: GarminSyncRun): string {
  const counts = result.counts
  const parts = [
    `${counts.activities ?? 0} run${counts.activities === 1 ? '' : 's'} checked`,
    `${counts.laps ?? 0} lap file${counts.laps === 1 ? '' : 's'} read`,
    `${counts.days ?? 0} day${counts.days === 1 ? '' : 's'} of recovery data`,
  ]
  const pending = counts.laps_deferred || counts.details_deferred ? ' Some activity files are still pending; sync again to continue.' : ''
  return `${formatEnum(result.status)}: ${parts.join(', ')}.${pending}${result.errors.length ? ` ${result.errors.join(' ')}` : ''}`
}
