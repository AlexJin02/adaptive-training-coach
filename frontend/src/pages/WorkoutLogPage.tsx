import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import { useResource } from '../api/hooks'
import { useCapabilities } from '../app/CapabilityProvider'
import { Icon } from '../components/Icon'
import { GarminLapTable, RunAnalysis, RunSummaryGrid, paceText, runFacts } from '../components/garmin'
import { HandoffExport } from '../components/handoff'
import { RunCharts, SimilarRunsPanel } from '../components/performance'
import { CompletedLapTable } from '../components/sessionDetails'
import { Button, Card, EmptyState, ErrorPanel, Field, FormActions, InlineNotice, LoadingGrid, Modal, PageHeader, Pill, SelectField, TextAreaField, formatEnum } from '../components/ui'
import { formatDate, formatDuration, formatNumber, formatPace, formatRaceTime, localIsoDate, parseDurationInput } from '../lib/format'
import type { CompletedSession, GarminActivity, StrideCheck } from '../types'

const runningTypes = ['EASY', 'LONG_RUN', 'QUALITY', 'RACE', 'UNCLASSIFIED']

export function WorkoutLogPage(): React.JSX.Element {
  const [params, setParams] = useSearchParams()
  const requestedSessionId = params.get('session_id') ?? ''
  const [adding, setAdding] = useState(params.get('action') === 'manual')
  const [sessionType, setSessionType] = useState('ALL')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [search, setSearch] = useState('')
  const resource = useResource(api.completedSessions, [])
  const runs = useMemo(() => (resource.data?.items ?? []).filter((session) => session.workout_kind === 'RUNNING'), [resource.data])
  const candidates = useMemo(() => runs.map((run) => ({ id: Number(run.id), label: `${run.date} · ${run.title ?? formatEnum(run.session_type)}${run.distance_km != null ? ` · ${formatNumber(run.distance_km, 1)} km` : ''}` })), [runs])
  const items = useMemo(() => runs.filter((session) => (sessionType === 'ALL' || session.session_type === sessionType) && (!dateFrom || session.date >= dateFrom) && (!dateTo || session.date <= dateTo) && (!search || `${session.title ?? ''} ${session.session_type} ${session.notes ?? ''} ${session.subjective_feedback_text ?? ''}`.toLowerCase().includes(search.toLowerCase()))), [dateFrom, dateTo, runs, search, sessionType])

  return <div className="page workouts-page">
    <PageHeader eyebrow="RUNS" title="Workout Log" description="Every run imported from Garmin, with full lap data, FIT analysis and your own notes." actions={<Button variant="ghost" icon="plus" onClick={() => setAdding(true)}>Add run without watch</Button>} />
    <RunInbox onCompleted={() => resource.reload()} />
    <Card className="filter-bar workout-filters"><div className="search-field"><Icon name="search" /><input aria-label="Search runs" placeholder="Search titles, notes or feedback" value={search} onChange={(event) => setSearch(event.target.value)} /></div><Field label="From" type="date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} /><Field label="To" type="date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} /><SelectField label="Run type" className="compact-field" value={sessionType} onChange={(event) => setSessionType(event.target.value)}><option value="ALL">All run types</option>{runningTypes.map((type) => <option key={type} value={type}>{formatEnum(type)}</option>)}</SelectField></Card>
    {resource.loading ? <LoadingGrid count={5} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : items.length ? <div className="workout-table"><div className="workout-row workout-head"><span>Date</span><span>Type</span><span>Run</span><span>Time · pace</span><span>Details</span></div>{items.map((session) => <WorkoutRow key={session.id} session={session} candidates={candidates} initialOpen={String(session.id) === requestedSessionId} onClose={() => { if (String(session.id) === requestedSessionId) setParams({}) }} onChanged={resource.reload} />)}</div> : <EmptyState icon="workouts" title={runs.length ? 'No matching runs' : 'No runs yet'} message="Sync Garmin to import your runs." />}
    <Modal open={adding} title="Add a run without a watch" onClose={() => { setAdding(false); setParams({}) }} wide>{adding && <ManualRunForm onSaved={() => { setAdding(false); setParams({}); resource.reload() }} />}</Modal>
  </div>
}

function RunInbox({ onCompleted }: { onCompleted: () => void }): React.JSX.Element {
  const { capabilities } = useCapabilities()
  const resource = useResource(api.garminRunInbox, [])
  const [selected, setSelected] = useState<GarminActivity | null>(null)
  const [syncing, setSyncing] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [syncFailed, setSyncFailed] = useState(false)
  const sync = async () => {
    setSyncing(true); setMessage(null); setSyncFailed(false)
    try {
      const result = await api.syncGarmin()
      setSyncFailed(result.status !== 'SUCCESS')
      setMessage(`${formatEnum(result.status)}: ${result.counts.activities ?? 0} runs checked, ${result.counts.laps ?? 0} lap files read, ${result.counts.days ?? 0} days received. ${result.errors.join(' ')}${result.counts.details_deferred || result.counts.laps_deferred ? ' Some activity files are pending; sync again to continue.' : ''}${result.counts.days_missing ? ` ${result.counts.days_missing} days had missing wellness data.` : ''}`)
      resource.reload(); onCompleted()
    } catch (reason) {
      setSyncFailed(true)
      setMessage(reason instanceof ApiError ? reason.message : 'Unable to sync Garmin.')
    } finally { setSyncing(false) }
  }
  const complete = () => { setSelected(null); resource.reload(); onCompleted() }
  const items = resource.data?.items ?? []
  return <Card className="run-inbox">
    <div className="run-inbox-heading"><div><span className="eyebrow">GARMIN</span><h2>Run Inbox</h2><p>Runs, laps and recovery are saved automatically. Add run type and optional RPE or feedback here.</p></div><Button variant="ghost" icon="arrow" disabled={syncing || !capabilities.garmin_sync_available} onClick={() => void sync()}>{syncing ? 'Syncing…' : 'Sync Garmin'}</Button></div>
    {!capabilities.garmin_sync_available && <InlineNotice title="Garmin MCP unavailable">Configure the authenticated Garmin MCP server on the backend.</InlineNotice>}
    {message && <InlineNotice tone={syncFailed ? 'warning' : 'success'}>{message}</InlineNotice>}
    {resource.loading ? <LoadingGrid count={1} /> : resource.error ? <ErrorPanel message={resource.error.message} onRetry={resource.reload} /> : items.length ? <div className="run-inbox-list">{items.map((run) => <article className="run-inbox-item" key={run.id}><div><strong>{run.title}</strong><span>{formatDate(run.date)}</span><small>{run.link_status === 'NEEDS_MATCH' ? 'Choose the matching existing workout' : 'Add missing observations'}</small></div><div className="run-inbox-metrics"><span><strong>{formatNumber(run.distance_km, 2)}</strong> km</span><span><strong>{formatRaceTime(run.timer_seconds)}</strong> timer</span></div><Button onClick={() => setSelected(run)}>Complete Review</Button></article>)}</div> : <p className="muted">No Garmin runs are waiting for review.</p>}
    <Modal open={Boolean(selected)} title="Post-Run Review" onClose={() => setSelected(null)} wide>{selected && <GarminRunReview run={selected} onSaved={complete} />}</Modal>
  </Card>
}

export function GarminRunReview({ run, onSaved }: { run: GarminActivity; onSaved: () => void }): React.JSX.Element {
  const session = run.completed_session
  const metric = (name: string) => typeof run.metrics[name] === 'number' ? run.metrics[name] as number : null
  return <div className="post-run-review stack-form">
    <Card title="Garmin measurements"><div className="form-grid four"><div><span className="field-label">Date</span><strong>{formatDate(run.date)}</strong></div><div><span className="field-label">Distance</span><strong>{formatNumber(run.distance_km, 2)} km</strong></div><div><span className="field-label">Time</span><strong>{formatRaceTime(run.timer_seconds)}</strong></div><div><span className="field-label">Average pace</span><strong>{formatPace(metric('average_pace_seconds_per_km'))} /km</strong></div><div><span className="field-label">Average HR</span><strong>{metric('average_hr') ?? 'Not available'}</strong></div><div><span className="field-label">Max HR</span><strong>{metric('max_hr') ?? 'Not available'}</strong></div><div><span className="field-label">Laps</span><strong>{run.laps?.length ? run.laps.length : 'Pending'}</strong></div><div><span className="field-label">Power</span><strong>{formatNumber(metric('power_w'))} W</strong></div></div></Card>
    <GarminRunEditor recordId={run.id} needsMatch={run.link_status === 'NEEDS_MATCH'} candidates={run.candidate_session_ids} session={session} onSaved={onSaved} />
  </div>
}

export function GarminRunEditForm({ session, onSaved, onCancel }: { session: CompletedSession; onSaved: () => void; onCancel: () => void }): React.JSX.Element {
  return <GarminRunEditor recordId={Number(session.garmin_record_id)} session={session} onSaved={onSaved} onCancel={onCancel} editing />
}

function GarminRunEditor({ recordId, session, onSaved, onCancel, needsMatch = false, candidates = [], editing = false }: { recordId: number; session?: CompletedSession | null; onSaved: () => void; onCancel?: () => void; needsMatch?: boolean; candidates?: number[]; editing?: boolean }): React.JSX.Element {
  const [sessionType, setSessionType] = useState(session?.session_type ?? 'UNCLASSIFIED')
  const [title, setTitle] = useState(session?.title ?? '')
  const [notes, setNotes] = useState(session?.notes ?? '')
  const [rpe, setRpe] = useState<number | null>(session?.rpe ?? null)
  const [matchId, setMatchId] = useState('')
  const [strideCheck, setStrideCheck] = useState<StrideCheck | ''>(session?.stride_check ?? '')
  const [feedbackText, setFeedbackText] = useState(session?.subjective_feedback_text ?? '')
  const [feedbackSource, setFeedbackSource] = useState<'VOICE' | 'TEXT' | 'NONE'>(session?.subjective_feedback_source ?? 'NONE')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const save = async () => {
    setBusy(true); setError(null)
    try {
      // On ambiguous matches, omitted observations preserve those already on the chosen workout.
      const observations = needsMatch ? {} : { session_type: sessionType, rpe, subjective_feedback_text: feedbackText.trim() || null, subjective_feedback_source: feedbackText.trim() ? feedbackSource === 'NONE' ? 'TEXT' as const : feedbackSource : 'NONE' as const, stride_check: strideCheck || null, ...(editing ? { title: title.trim() || null, notes: notes.trim() || null } : {}) }
      await api.reviewGarminRun(recordId, { ...observations, ...(matchId ? { completed_session_id: Number(matchId) } : {}) })
      onSaved()
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Unable to save this run.') }
    finally { setBusy(false) }
  }
  return <div className="run-review-editor">
    {editing && <InlineNotice>Distance, time, heart rate, laps and other measurements come from Garmin and are refreshed on sync. You can edit your own observations here.</InlineNotice>}
    {needsMatch && <SelectField label="Matching existing workout" value={matchId} onChange={(event) => setMatchId(event.target.value)}><option value="">Choose a workout</option>{candidates.map((id) => <option value={id} key={id}>Workout #{id}</option>)}</SelectField>}
    {!needsMatch && <>
      <div className="form-grid two"><SelectField label="Run type" value={sessionType} onChange={(event) => setSessionType(event.target.value)}>{runningTypes.map((item) => <option key={item} value={item}>{formatEnum(item)}</option>)}</SelectField>{editing && <Field label="Title" value={title} onChange={(event) => setTitle(event.target.value)} />}</div>
      <SelectField label="Strides in this run" value={strideCheck} onChange={(event) => setStrideCheck(event.target.value as StrideCheck | '')} hint="Your answer overrides FIT detection. A fast start in the first minute is never counted as a stride by default."><option value="">Not confirmed · use FIT detection</option><option value="NONE">No strides in this run</option><option value="PRESENT">I did strides</option></SelectField>
      <fieldset className="rpe-picker"><legend>RPE · optional</legend><p className="muted">1 is very easy; 10 is maximal. Leave blank if not recorded.</p><div>{Array.from({ length: 10 }, (_, index) => index + 1).map((value) => <button type="button" aria-pressed={rpe === value} className={rpe === value ? 'selected' : ''} key={value} onClick={() => setRpe(rpe === value ? null : value)}>{value}</button>)}</div></fieldset>
      <RunningFeedbackRecorder text={feedbackText} source={feedbackSource} onChange={(text, source) => { setFeedbackText(text); setFeedbackSource(source) }} />
      {editing && <TextAreaField label="Notes" rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="Conditions, shoes, route…" />}
    </>}
    {error && <InlineNotice tone="warning">{error}</InlineNotice>}
    <FormActions>{onCancel && <Button type="button" variant="ghost" disabled={busy} onClick={onCancel}>Cancel</Button>}<Button disabled={busy || (needsMatch && !matchId)} onClick={() => void save()}>{busy ? 'Saving…' : editing ? 'Save changes' : 'Save review'}</Button></FormActions>
  </div>
}

function WorkoutRow({ session, onChanged, initialOpen = false, onClose, candidates = [] }: { session: CompletedSession; onChanged: () => void; initialOpen?: boolean; onClose?: () => void; candidates?: Array<{ id: number; label: string }> }): React.JSX.Element {
  const [open, setOpen] = useState(initialOpen)
  useEffect(() => { if (initialOpen) setOpen(true) }, [initialOpen])
  const [editing, setEditing] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [syncing, setSyncing] = useState(false)
  const [syncNotice, setSyncNotice] = useState<{ tone: 'success' | 'warning'; text: string } | null>(null)
  const [exporting, setExporting] = useState(false)
  const closeDetail = () => { setEditing(false); setOpen(false); onClose?.() }
  const garminRun = session.objective_source === 'GARMIN' && session.garmin_record_id != null
  const facts = runFacts(session)
  const loadExport = useCallback(() => api.sessionHandoff(session.id), [session.id])
  const saveStrideCheck = async (check: StrideCheck | null) => {
    try { await api.reviewGarminRun(Number(session.garmin_record_id), { stride_check: check }); onChanged() }
    catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Unable to save your stride record.') }
  }
  const syncWithGarmin = async () => {
    setSyncing(true); setSyncNotice(null)
    try {
      const result = await api.syncSessionWithGarmin(session.id)
      setSyncNotice({ tone: result.errors.length ? 'warning' : 'success', text: `Synced Garmin activity #${result.garmin_activity_id}: ${result.laps} laps${result.strides ? `, ${result.strides} strides` : ''}.${result.errors.length ? ` ${result.errors.join(' ')}` : ''}` })
      onChanged()
    } catch (reason) {
      setSyncNotice({ tone: 'warning', text: reason instanceof ApiError ? reason.message : 'Unable to sync this run with Garmin.' })
    } finally { setSyncing(false) }
  }
  const deleteRecord = async () => { setBusy(true); setError(null); try { await api.deleteCompletedSession(session.id); closeDetail(); onChanged() } catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Unable to delete this run.') } finally { setBusy(false) } }
  const controls = confirmDelete ? <InlineNotice tone="warning" title="Permanently delete this run?"><p>This cannot be undone{garminRun ? '; the Garmin activity will not be re-imported on later syncs' : ''}.</p><div className="button-row"><Button variant="ghost" disabled={busy} onClick={() => setConfirmDelete(false)}>Cancel</Button><Button variant="danger" disabled={busy} onClick={() => void deleteRecord()}>{busy ? 'Deleting…' : 'Delete permanently'}</Button></div></InlineNotice> : <>{syncNotice && <InlineNotice tone={syncNotice.tone}>{syncNotice.text}</InlineNotice>}<FormActions><Button variant="danger" onClick={() => setConfirmDelete(true)}>Delete run</Button><Button variant="ghost" icon="refresh" disabled={syncing} onClick={() => void syncWithGarmin()}>{syncing ? 'Syncing with Garmin…' : 'Sync with Garmin FIT'}</Button><Button variant="ghost" icon="download" onClick={() => setExporting(true)}>Export for ChatGPT</Button><Button variant="ghost" icon="edit" onClick={() => setEditing(true)}>Edit run</Button></FormActions></>
  return <>
    <article className="workout-row"><span data-label="Date">{formatDate(session.date)}<small>{session.start_time ?? ''}</small></span><span data-label="Type"><Pill tone={session.session_type === 'QUALITY' || session.session_type === 'RACE' ? 'moderate' : 'run'}>{formatEnum(session.session_type)}</Pill></span><span data-label="Run"><strong>{session.title ?? formatEnum(session.session_type)}</strong><small>{session.distance_km != null ? `${formatNumber(session.distance_km, 2)} km` : ''}{session.garmin_laps?.length ? ` · ${session.garmin_laps.length} laps` : ''}{session.stride_summary?.strides ? ` · ${session.stride_summary.strides} strides` : ''}</small></span><span data-label="Time · pace">{formatRaceTime(facts.timer_seconds)}<small>{paceText(facts.pace)}{facts.average_hr != null ? ` · ${formatNumber(facts.average_hr)} bpm` : ''}{session.rpe ? ` · RPE ${session.rpe}` : ''}</small></span><span data-label="Details"><Button variant="ghost" aria-label={`View ${session.title ?? session.session_type}`} icon="chevron" onClick={() => setOpen(true)} /></span></article>
    <Modal open={open} title={editing ? 'Edit run' : session.title ?? formatEnum(session.session_type)} onClose={closeDetail} wide>{editing ? garminRun ? <GarminRunEditForm session={session} onCancel={() => setEditing(false)} onSaved={() => { closeDetail(); onChanged() }} /> : <ManualRunForm editingSession={session} onCancel={() => setEditing(false)} onSaved={() => { closeDetail(); onChanged() }} /> : <div className="stack-form">
      <div className="run-detail-head"><div><span>Date</span><strong>{formatDate(session.date)}{session.start_time ? ` · ${session.start_time}` : ''}</strong></div><div><span>Run type</span><strong>{formatEnum(session.session_type)}</strong></div><div><span>RPE</span><strong>{session.rpe ?? 'Not recorded'}</strong></div><div><span>Source</span><strong>{garminRun ? `Garmin #${session.garmin_activity_id}` : 'Recorded by you'}</strong></div></div>
      <RunSummaryGrid session={session} />
      {garminRun ? <><RunCharts sessionId={Number(session.id)} /><GarminLapTable laps={session.garmin_laps} meta={session.garmin_laps_meta} /><RunAnalysis analysis={session.garmin_laps_meta?.analysis} summary={session.stride_summary} onStrideCheck={saveStrideCheck} /><SimilarRunsPanel sessionId={Number(session.id)} candidates={candidates} /></> : <>{session.splits?.length ? <><p className="muted">Laps below were recorded before Garmin sync; use “Sync with Garmin FIT” to replace them with the watch's laps.</p><CompletedLapTable records={session.splits} /></> : <InlineNotice>No Garmin data linked yet. “Sync with Garmin FIT” looks for this run in Garmin on the same date.</InlineNotice>}</>}
      {session.subjective_feedback_text && <Card title="How this run felt"><p>{session.subjective_feedback_text}</p><p className="card-note">{session.subjective_feedback_source === 'VOICE' ? 'Voice transcript, reviewed by athlete' : 'Written by athlete'}</p></Card>}
      {session.notes && <Card title="Notes"><p>{session.notes}</p></Card>}
      {error && <InlineNotice tone="warning">{error}</InlineNotice>}
      {controls}
    </div>}</Modal>
    <Modal open={exporting} title="Export this run for ChatGPT" onClose={() => setExporting(false)} wide>{exporting && <HandoffExport load={loadExport} filename={() => `garmin-handoff-${session.date}-${session.id}.md`} description="This run in the fixed handoff format (summary, every lap, halves, strides), plus the 7 days before it, 4-week volume, that morning's recovery and your notes. Paste it into ChatGPT together with your question." />}</Modal>
  </>
}

interface RunDraft {
  date: string; start_time: string; session_type: string; title: string; duration: string; rpe: string; notes: string
  distance_km: string; average_pace: string; average_hr: string; max_hr: string; elevation_m: string; cadence: string; power_w: string
}

const text = (value: unknown): string => value == null ? '' : String(value)

function runDraft(session?: CompletedSession): RunDraft {
  if (!session) return { date: localIsoDate(), start_time: '', session_type: 'EASY', title: 'Easy Run', duration: '45:00', rpe: '', notes: '', distance_km: '', average_pace: '', average_hr: '', max_hr: '', elevation_m: '', cadence: '', power_w: '' }
  return {
    date: session.date, start_time: session.start_time?.slice(0, 5) ?? '', session_type: session.session_type, title: session.title ?? '', duration: formatDuration(session.duration_minutes), rpe: text(session.rpe), notes: session.notes ?? '',
    distance_km: text(session.distance_km), average_pace: session.average_pace_seconds_per_km != null ? formatPace(session.average_pace_seconds_per_km) : '', average_hr: text(session.average_hr), max_hr: text(session.max_hr), elevation_m: text(session.elevation_m), cadence: text(session.cadence), power_w: text(session.power_w),
  }
}

function ManualRunForm({ onSaved, editingSession, onCancel }: { onSaved: () => void; editingSession?: CompletedSession; onCancel?: () => void }): React.JSX.Element {
  const [form, setForm] = useState<RunDraft>(runDraft(editingSession))
  const [feedbackText, setFeedbackText] = useState(editingSession?.subjective_feedback_text ?? '')
  const [feedbackSource, setFeedbackSource] = useState<'VOICE' | 'TEXT' | 'NONE'>(editingSession?.subjective_feedback_source ?? 'NONE')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const set = (key: keyof RunDraft, value: string) => setForm((current) => ({ ...current, [key]: value }))
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setError(null)
    const duration = parseDurationInput(form.duration); const rpe = form.rpe === '' ? null : Number(form.rpe)
    if (duration == null || duration < 1) { setError('Duration must be at least one minute and use minutes, M:SS, or H:MM:SS.'); return }
    if (rpe != null && (!Number.isFinite(rpe) || rpe < 1 || rpe > 10)) { setError('When entered, RPE must be between 1 and 10.'); return }
    const number = (value: string) => value === '' ? null : Number(value)
    const payload = {
      date: form.date, start_time: form.start_time || null, workout_kind: 'RUNNING' as const, session_type: form.session_type, title: form.title || null, duration_minutes: duration, rpe, notes: form.notes || null,
      // Kept silently so editing an old run never changes links or laps recorded earlier.
      planned_session_id: editingSession?.planned_session_id ?? null, interval_blocks: editingSession?.interval_blocks ?? [], splits: editingSession?.splits ?? [],
      distance_km: number(form.distance_km), average_pace: form.average_pace || null, average_hr: number(form.average_hr), max_hr: number(form.max_hr), elevation_m: number(form.elevation_m), cadence: number(form.cadence), power_w: number(form.power_w),
      subjective_feedback_text: feedbackText.trim() || null, subjective_feedback_source: feedbackText.trim() ? feedbackSource === 'NONE' ? 'TEXT' : feedbackSource : 'NONE',
    }
    setBusy(true)
    try { if (editingSession) await api.updateCompletedSession(editingSession.id, payload); else await api.createCompletedSession(payload); onSaved() }
    catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Unable to save this run.') }
    finally { setBusy(false) }
  }
  return <form className="stack-form workout-form" onSubmit={(event) => void submit(event)}>
    {!editingSession && <InlineNotice title="Runs normally come from Garmin">Use this only for a run your watch did not record (treadmill without the watch, a forgotten watch).</InlineNotice>}
    <div className="form-grid three">
      <SelectField label="Run type" value={form.session_type} onChange={(event) => set('session_type', event.target.value)}>{runningTypes.map((item) => <option key={item} value={item}>{formatEnum(item)}</option>)}</SelectField>
      <Field label="Title" value={form.title} onChange={(event) => set('title', event.target.value)} />
      <Field label="Date" required type="date" value={form.date} onChange={(event) => set('date', event.target.value)} />
      <Field label="Start time" type="time" value={form.start_time} onChange={(event) => set('start_time', event.target.value)} />
      <Field label="Duration" required inputMode="text" placeholder="45:00 or 1:05:01" value={form.duration} onChange={(event) => set('duration', event.target.value)} hint="M:SS or H:MM:SS; a plain number is minutes." />
      <Field label="RPE (1–10) · optional" type="number" min="1" max="10" value={form.rpe} onChange={(event) => set('rpe', event.target.value)} />
      <Field label="Distance (km)" type="number" min="0" step="0.01" value={form.distance_km} onChange={(event) => set('distance_km', event.target.value)} />
      <Field label="Average pace" placeholder="5:12" value={form.average_pace} onChange={(event) => set('average_pace', event.target.value)} />
      <Field label="Average HR" type="number" min="0" value={form.average_hr} onChange={(event) => set('average_hr', event.target.value)} />
      <Field label="Max HR" type="number" min="0" value={form.max_hr} onChange={(event) => set('max_hr', event.target.value)} />
      <Field label="Elevation gain (m)" type="number" value={form.elevation_m} onChange={(event) => set('elevation_m', event.target.value)} />
      <Field label="Cadence (spm)" type="number" value={form.cadence} onChange={(event) => set('cadence', event.target.value)} />
    </div>
    <RunningFeedbackRecorder text={feedbackText} source={feedbackSource} onChange={(value, source) => { setFeedbackText(value); setFeedbackSource(source) }} />
    <TextAreaField label="Notes" rows={3} value={form.notes} onChange={(event) => set('notes', event.target.value)} placeholder="Conditions, shoes, route…" />
    {error && <InlineNotice tone="warning">{error}</InlineNotice>}
    <FormActions>{onCancel && <Button type="button" variant="ghost" disabled={busy} onClick={onCancel}>Cancel</Button>}<Button type="submit" disabled={busy}>{busy ? 'Saving…' : editingSession ? 'Save changes' : 'Save run'}</Button></FormActions>
  </form>
}

function RunningFeedbackRecorder({ text, source, onChange }: { text: string; source: 'VOICE' | 'TEXT' | 'NONE'; onChange: (text: string, source: 'VOICE' | 'TEXT' | 'NONE') => void }): React.JSX.Element {
  const { capabilities } = useCapabilities()
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const [recording, setRecording] = useState(false)
  const [audio, setAudio] = useState<Blob | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const start = async () => {
    setError(null)
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') { setError('Audio recording is not supported in this browser.'); return }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream; chunksRef.current = []
      const recorder = new MediaRecorder(stream)
      recorderRef.current = recorder
      recorder.ondataavailable = (event) => { if (event.data.size) chunksRef.current.push(event.data) }
      recorder.onstop = () => { setAudio(new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' })); stream.getTracks().forEach((track) => track.stop()); streamRef.current = null }
      recorder.start(); setRecording(true)
    } catch { setError('Microphone access was denied or unavailable.') }
  }
  const stop = () => { recorderRef.current?.stop(); recorderRef.current = null; setRecording(false) }
  const remove = () => { if (recording) stop(); setAudio(null); onChange('', 'NONE'); setError(null) }
  const transcribe = async () => {
    if (!audio) return
    setBusy(true); setError(null)
    try { const result = await api.transcribeRunningFeedback(audio); onChange(result.transcript, 'VOICE'); setAudio(null) } catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Unable to transcribe this recording.') } finally { setBusy(false) }
  }
  return <Card className="running-feedback-card" title="How did this run feel?"><p className="muted">Optional. Record a short note, review the transcript, or type directly. Keep this page open while transcription finishes.</p><div className="button-row">{recording ? <Button variant="danger" onClick={stop}>Stop</Button> : <Button icon="mic" disabled={!capabilities.transcription || busy} onClick={() => void start()}>{audio || source === 'VOICE' ? 'Re-record' : 'Record'}</Button>}{audio && <Button disabled={busy} onClick={() => void transcribe()}>{busy ? 'Transcribing…' : 'Transcribe'}</Button>}{(audio || text) && <Button variant="ghost" disabled={busy} onClick={remove}>Delete</Button>}</div>{!capabilities.transcription && <InlineNotice title="Voice transcription unavailable">You can still type feedback below or save without it.</InlineNotice>}{error && <InlineNotice tone="warning">{error} Your workout has not been saved yet.</InlineNotice>}<TextAreaField label="Transcript" rows={5} value={text} onChange={(event) => onChange(event.target.value, event.target.value.trim() ? source === 'VOICE' ? 'VOICE' : 'TEXT' : 'NONE')} placeholder="前半程很輕鬆；第六公里後腿有點沉。RPE 大約 7。" hint="Editable text is the source of truth. Raw audio is not retained after successful transcription." /></Card>
}
