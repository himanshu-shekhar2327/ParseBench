import { useEffect, useState } from 'react'
import {
  ArrowLeft, Check, Clock3, Columns2, Copy, Download, FileText,
  Play, ScanSearch, Table2, Trash2, TriangleAlert,
} from 'lucide-react'

import BoxViewer from './BoxViewer'
import { ApiError, isPageable, type PagesResult } from '../lib/api'
import { finestCountLabel } from '../lib/boxes'
import { formatRunTime, type SavedRun } from '../lib/library'
import { deleteRun, documentFile, documentPages, getRun } from '../lib/libraryApi'
import { PARSERS } from '../lib/parsers'

type RunDetailProps = {
  runId: number
  onBack: () => void
  onRunAgain: (file: File, parserId: string) => void
  onOpenInCompare: (file: File) => void
  onDeleted: () => void
}

function stem(filename: string) {
  return filename.replace(/\.[^.]+$/, '')
}

const STATUS_LABEL = { success: 'Success', partial: 'Partial', failed: 'Failed', timeout: 'Timed out' } as const
const STATUS_STYLE = {
  success: 'bg-emerald-50 text-emerald-700',
  partial: 'bg-amber-50 text-amber-700',
  failed: 'bg-rose-50 text-rose-700',
  timeout: 'bg-rose-50 text-rose-700',
} as const

/** One saved run: its metrics, Markdown and bounding boxes. Remount with a new key per run. */
export default function RunDetail({ runId, onBack, onRunAgain, onOpenInCompare, onDeleted }: RunDetailProps) {
  const [run, setRun] = useState<SavedRun | null>(null)
  const [loadError, setLoadError] = useState('')
  const [notFound, setNotFound] = useState(false)
  const [pages, setPages] = useState<PagesResult | null>(null)
  const [pagesError, setPagesError] = useState('')
  const [tab, setTab] = useState<'output' | 'boxes'>('output')
  const [busy, setBusy] = useState('')
  const [actionError, setActionError] = useState('')
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    let cancelled = false
    getRun(runId)
      .then((loaded) => {
        if (cancelled) return
        setRun(loaded)
        if ((loaded.status === 'success' || loaded.status === 'partial') && isPageable(loaded.filename)) {
          documentPages(loaded.document_id)
            .then((result) => { if (!cancelled) setPages(result) })
            .catch((e) => { if (!cancelled) setPagesError(e instanceof Error ? e.message : 'Could not render the pages.') })
        }
      })
      .catch((e) => {
        if (cancelled) return
        if (e instanceof ApiError && e.status === 404) setNotFound(true)
        else setLoadError(e instanceof Error ? e.message : 'Could not load this run.')
      })
    return () => { cancelled = true }
  }, [runId])

  async function withFile(label: string, onFile: (file: File) => void) {
    if (!run) return
    setBusy(label)
    setActionError('')
    try {
      onFile(await documentFile(run.document_id, run.filename))
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'Could not load the document.')
    } finally {
      setBusy('')
    }
  }

  async function remove() {
    if (!run || !window.confirm(`Delete this ${run.parser_name} run of ${run.filename}?`)) return
    setBusy('delete')
    try {
      await deleteRun(run.id)
      onDeleted()
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'Could not delete the run.')
      setBusy('')
    }
  }

  async function copyMarkdown() {
    if (!run) return
    try {
      await navigator.clipboard.writeText(run.output_markdown)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1600)
    } catch {
      setActionError('Clipboard access failed. Select and copy the output manually.')
    }
  }

  function downloadMarkdown() {
    if (!run) return
    const url = URL.createObjectURL(new Blob([run.output_markdown], { type: 'text/markdown' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `${stem(run.filename)}-${run.parser_id}.md`
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  const back = (
    <button onClick={onBack} className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-800">
      <ArrowLeft size={14} /> Back to runs
    </button>
  )

  if (notFound) {
    return (
      <div>
        {back}
        <p className="mt-6 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600">This run no longer exists. It may have been deleted.</p>
      </div>
    )
  }
  if (loadError) {
    return (
      <div>
        {back}
        <p role="alert" className="mt-6 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{loadError}</p>
      </div>
    )
  }
  if (!run) return <div>{back}<div className="mt-6 h-64 animate-pulse rounded-2xl bg-slate-100" /></div>

  const info = PARSERS.find((p) => p.id === run.parser_id)
  const pageable = isPageable(run.filename)
  const metrics = [
    { label: 'Processing time', value: run.latency_seconds == null ? '—' : `${run.latency_seconds.toFixed(2)}s`, note: run.cold_start ? 'Includes model loading (first run)' : 'Parser execution time', icon: Clock3 },
    { label: 'Boxes found', value: finestCountLabel(run), note: run.boxes_note ?? 'Most detailed level', icon: ScanSearch },
    { label: 'Tables detected', value: run.table_count == null ? 'Not available' : String(run.table_count), note: 'From the parser\'s output', icon: Table2 },
    { label: 'Characters', value: run.output_characters.toLocaleString(), note: `${run.format.toUpperCase()} document`, icon: FileText },
  ]

  return (
    <div>
      {back}
      <div className="mt-4 flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div>
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: info?.color ?? '#94a3b8' }} />
            {run.parser_name} · {formatRunTime(run.created_at, new Date())} · Run #{run.id}
          </div>
          <h1 className="mt-2 break-all text-2xl font-bold tracking-tight text-slate-950">{run.filename}</h1>
          <span className={`mt-2 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${STATUS_STYLE[run.status]}`}>
            {run.status === 'success' ? <Check size={11} /> : <TriangleAlert size={11} />} {STATUS_LABEL[run.status]}
          </span>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={() => withFile('again', (file) => onRunAgain(file, run.parser_id))} disabled={!!busy} className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50">
            <Play size={13} fill="currentColor" /> {busy === 'again' ? 'Loading…' : 'Run again'}
          </button>
          <button onClick={() => withFile('compare', onOpenInCompare)} disabled={!!busy} className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50">
            <Columns2 size={13} /> {busy === 'compare' ? 'Loading…' : 'Open in Compare'}
          </button>
          <button onClick={remove} disabled={!!busy} className="inline-flex items-center gap-2 rounded-lg border border-rose-200 bg-white px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50">
            <Trash2 size={13} /> Delete
          </button>
        </div>
      </div>
      <p className="mt-2 text-[11px] text-slate-400">Run again loads this document and parser on the Benchmark page; nothing runs until you click Run.</p>
      {actionError && <p role="alert" className="mt-3 text-xs text-rose-600">{actionError}</p>}

      {run.status !== 'success' && run.status !== 'partial' ? (
        <p className="mt-6 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm leading-6 text-rose-700">{run.error}</p>
      ) : (
        <>
          {run.status === 'partial' && (
            <p role="status" className="mt-6 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-800">{run.error}</p>
          )}
          <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {metrics.map((metric) => (
              <div key={metric.label} className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-slate-500">{metric.label}</span>
                  <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><metric.icon size={16} /></span>
                </div>
                <div className="mt-3 text-xl font-bold tracking-tight text-slate-900">{metric.value}</div>
                <div className="mt-1.5 text-[10px] text-slate-400">{metric.note}</div>
              </div>
            ))}
          </div>

          <section className="mt-6 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm sm:p-6">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200">
              <div className="flex gap-5">
                <button onClick={() => setTab('output')} className={`border-b-2 pb-3 text-xs font-semibold ${tab === 'output' ? 'border-indigo-600 text-indigo-700' : 'border-transparent text-slate-400'}`}>Parsed output</button>
                <button onClick={() => setTab('boxes')} className={`inline-flex items-center gap-1.5 border-b-2 pb-3 text-xs font-semibold ${tab === 'boxes' ? 'border-indigo-600 text-indigo-700' : 'border-transparent text-slate-400'}`}><ScanSearch size={14} /> Bounding boxes</button>
              </div>
              {tab === 'output' && (
                <div className="flex gap-2 pb-3">
                  <button onClick={copyMarkdown} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-[11px] font-semibold text-slate-600 hover:bg-slate-50">{copied ? <Check size={13} /> : <Copy size={13} />}{copied ? 'Copied' : 'Copy'}</button>
                  <button onClick={downloadMarkdown} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-[11px] font-semibold text-slate-600 hover:bg-slate-50"><Download size={13} /> Download .md</button>
                </div>
              )}
            </div>
            {tab === 'output' ? (
              <pre className="max-h-[560px] overflow-auto whitespace-pre-wrap rounded-xl bg-slate-950 p-5 font-mono text-xs leading-6 text-slate-100">{run.output_markdown || '(empty output)'}</pre>
            ) : !pageable ? (
              <p className="text-sm text-slate-500">Bounding boxes need a PDF or image.</p>
            ) : pagesError ? (
              <p role="alert" className="text-sm text-rose-600">{pagesError}</p>
            ) : pages ? (
              <BoxViewer
                pages={pages.pages}
                boxes={run.boxes}
                levels={run.box_levels}
                note={run.boxes_note}
                downloadName={`${stem(run.filename)}-${run.parser_id}`}
                runId={run.id}
                totalPages={pages.page_count}
              />
            ) : (
              <div className="h-64 animate-pulse rounded-xl bg-slate-100" />
            )}
          </section>
        </>
      )}
    </div>
  )
}
