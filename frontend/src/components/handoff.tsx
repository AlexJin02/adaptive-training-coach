import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import { Button, Field, FormActions, InlineNotice, LoadingGrid } from './ui'

/**
 * Preview, copy and download the fixed-format Markdown handoff for ChatGPT.
 * With ``initialDate`` the athlete can pick the day; otherwise ``load`` is called with ''.
 */
export function HandoffExport({ load, filename, initialDate, description }: { load: (day: string) => Promise<string>; filename: (day: string) => string; initialDate?: string; description?: string }): React.JSX.Element {
  const [day, setDay] = useState(initialDate ?? '')
  const [text, setText] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const preview = useRef<HTMLTextAreaElement | null>(null)
  useEffect(() => {
    let active = true
    setLoading(true); setError(null); setCopied(false)
    load(day)
      .then((value) => { if (active) setText(value) })
      .catch((reason: unknown) => { if (active) setError(reason instanceof ApiError ? reason.message : 'Unable to build the export.') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [day, load])
  const copy = async () => {
    setCopied(false)
    try {
      if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text)
      else throw new Error('Clipboard API unavailable')
      setCopied(true)
    } catch {
      // Older or non-secure browsers: select the text so the copy command (or the user) can take it.
      preview.current?.focus(); preview.current?.select()
      setCopied(document.execCommand?.('copy') ?? false)
    }
  }
  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url; link.download = filename(day); link.click()
    URL.revokeObjectURL(url)
  }
  return <div className="handoff-export">
    <div className="handoff-toolbar">
      {initialDate ? <Field label="Day" type="date" value={day} max={initialDate} onChange={(event) => { if (event.target.value) setDay(event.target.value) }} /> : <span />}
      <FormActions><Button variant="ghost" icon="download" disabled={loading || !text} onClick={download}>Download .md</Button><Button disabled={loading || !text} onClick={() => void copy()}>{copied ? 'Copied ✓' : 'Copy'}</Button></FormActions>
    </div>
    <p className="muted">{description ?? "Fixed-format Markdown with the day's runs (summary, every lap, halves, strides), the previous 7 days, 4-week volume, last night's recovery, climbing and your own notes. Paste it into ChatGPT together with your question. Sync Garmin first so recovery and laps are complete."}</p>
    {error ? <InlineNotice tone="warning">{error}</InlineNotice> : loading ? <LoadingGrid count={1} /> : <textarea ref={preview} className="handoff-preview" aria-label="Export preview" readOnly value={text} />}
  </div>
}
