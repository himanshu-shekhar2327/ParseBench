import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft, Check, Columns2, Copy, Download, FileDown, FileText, FolderOpen, MoreHorizontal,
  Play, Search, Sparkles, Trash2, UploadCloud, X,
} from 'lucide-react'

import SavedComparison from './SavedComparison'
import { formatAgreement } from '../lib/agreement'
import { isPageable } from '../lib/api'
import { formatBytes } from '../lib/format'
import {
  formatRunTime, latestRunPerParser,
  type DocumentDetail, type DocumentSummary, type RunSummary, type SampleDocument,
} from '../lib/library'
import {
  deleteDocument, documentFile, documentFileUrl, getDocument, getRecommendation,
  listDocuments, listSamples, reportUrl, sampleFile, thumbnailUrl,
} from '../lib/libraryApi'
import { PARSERS } from '../lib/parsers'
import { docTypeLabel, formatCost, summaryText, type Recommendation } from '../lib/recommend'

type DocumentsViewProps = {
  onRun: (file: File) => void
  onCompare: (file: File) => void
  onOpenRun: (id: number) => void
}

type Library = { key: string; documents: DocumentSummary[]; totalBytes: number; error: string }

function formatLabel(extension: string) {
  return extension.replace(/^\./, '').toUpperCase()
}

function facts(doc: Pick<DocumentSummary, 'extension' | 'page_count' | 'size_bytes'>) {
  const size = doc.page_count != null ? `${doc.page_count} page${doc.page_count === 1 ? '' : 's'}` : formatBytes(doc.size_bytes)
  return `${formatLabel(doc.extension)} · ${size}`
}

function plural(count: number, word: string) {
  return `${count.toLocaleString()} ${word}${count === 1 ? '' : 's'}`
}

function boxesLabel(run: RunSummary) {
  return run.box_count && run.box_level ? plural(run.box_count, run.box_level) : '—'
}

/** Page-one thumbnail over a format tile; the tile shows if the image can't load. */
function Thumbnail({ doc, className }: { doc: Pick<DocumentSummary, 'id' | 'filename' | 'extension'>; className: string }) {
  return (
    <div className={`relative flex items-center justify-center overflow-hidden bg-slate-100 ${className}`}>
      <span className="flex flex-col items-center gap-1 text-slate-400">
        <FileText size={26} />
        <span className="text-[11px] font-bold tracking-wider">{formatLabel(doc.extension)}</span>
      </span>
      {isPageable(doc.filename) && (
        <img
          src={thumbnailUrl(doc.id)}
          alt=""
          loading="lazy"
          onError={(e) => { e.currentTarget.style.display = 'none' }}
          className="absolute inset-0 h-full w-full bg-white object-contain object-top"
        />
      )}
    </div>
  )
}

function ParserDots({ parserIds }: { parserIds: readonly string[] }) {
  const ran = PARSERS.filter((p) => parserIds.includes(p.id))
  return (
    <span className="inline-flex items-center gap-1" title={ran.length ? `Run with ${ran.map((p) => p.name).join(', ')}` : 'Not run'}>
      {PARSERS.map((p) => (
        <span
          key={p.id}
          className="h-2.5 w-2.5 rounded-full border"
          style={parserIds.includes(p.id) ? { backgroundColor: p.color, borderColor: p.color } : { borderColor: '#cbd5e1' }}
        />
      ))}
    </span>
  )
}

const STATUS_STYLE = {
  success: 'bg-emerald-50 text-emerald-700',
  partial: 'bg-amber-50 text-amber-700',
  failed: 'bg-rose-50 text-rose-700',
  timeout: 'bg-amber-50 text-amber-700',
} as const
const STATUS_LABEL = { success: 'Success', partial: 'Partial', failed: 'Failed', timeout: 'Timed out' } as const

/** The verdict for this document: which parser to use and why, with the report and a copyable summary. */
function RecommendationCard({ documentId, rec, error }: { documentId: string; rec: Recommendation | null; error: string }) {
  const [copied, setCopied] = useState<'' | 'copied' | 'failed'>('')

  async function copySummary() {
    if (!rec) return
    try {
      await navigator.clipboard.writeText(summaryText(rec))
      setCopied('copied')
    } catch {
      setCopied('failed')
    }
    window.setTimeout(() => setCopied(''), 2000)
  }

  if (error) {
    return <p role="alert" className="mt-6 rounded-xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-700">Could not load the recommendation: {error}</p>
  }
  if (!rec) return <div className="mt-6 h-28 animate-pulse rounded-2xl bg-slate-100" />

  const { verdict } = rec
  const winner = PARSERS.find((p) => p.id === verdict.parser_id)
  return (
    <section className="mt-6 rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50/70 to-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-indigo-700">
            <Sparkles size={12} /> Recommendation
          </p>
          <h2 className="mt-2 flex items-start gap-2 text-base font-bold leading-6 text-slate-900">
            {winner && <span className="mt-1.5 h-3 w-3 shrink-0 rounded-full" style={{ backgroundColor: winner.color }} />}
            {verdict.headline}
          </h2>
        </div>
        <div className="flex flex-wrap gap-2">
          <a href={reportUrl(documentId)} className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-700">
            <FileDown size={13} /> Download report
          </a>
          <button onClick={copySummary} className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
            {copied === 'copied' ? <Check size={13} /> : <Copy size={13} />}
            {copied === 'copied' ? 'Copied' : copied === 'failed' ? 'Could not copy' : 'Copy summary'}
          </button>
        </div>
      </div>
      {verdict.reasons.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-xs leading-5 text-slate-700">
          {verdict.reasons.map((reason) => <li key={reason}>{reason}</li>)}
        </ul>
      )}
      {verdict.alternative && <p className="mt-2 text-xs font-medium text-emerald-800">{verdict.alternative}</p>}
      <div className="mt-3 space-y-1 border-t border-indigo-100 pt-3 text-[11px] leading-4 text-slate-500">
        {rec.caveats.map((caveat) => <p key={caveat}>{caveat}</p>)}
        <p>Costs are list-price estimates (≈); edit backend/costs.py to match your plan.</p>
      </div>
    </section>
  )
}

type DetailProps = {
  documentId: string
  onBack: () => void
  onRun: (file: File) => void
  onCompare: (file: File) => void
  onOpenRun: (id: number) => void
  onCompareRuns: (runIds: number[], documentId: string) => void
  onDeleted: () => void
}

/** One document: file facts, how each parser did, and every run. Remount per document. */
function DocumentDetailPanel({ documentId, onBack, onRun, onCompare, onOpenRun, onCompareRuns, onDeleted }: DetailProps) {
  const [doc, setDoc] = useState<DocumentDetail | null>(null)
  const [loadError, setLoadError] = useState('')
  const [rec, setRec] = useState<Recommendation | null>(null)
  const [recError, setRecError] = useState('')
  const [busy, setBusy] = useState('')
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    let cancelled = false
    getDocument(documentId)
      .then((loaded) => { if (!cancelled) setDoc(loaded) })
      .catch((e) => { if (!cancelled) setLoadError(e instanceof Error ? e.message : 'Could not load this document.') })
    getRecommendation(documentId)
      .then((loaded) => { if (!cancelled) setRec(loaded) })
      .catch((e) => { if (!cancelled) setRecError(e instanceof Error ? e.message : 'Unknown error.') })
    return () => { cancelled = true }
  }, [documentId])

  async function withFile(label: string, onFile: (file: File) => void) {
    if (!doc) return
    setBusy(label)
    setActionError('')
    try {
      onFile(await documentFile(doc.id, doc.filename))
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'Could not load the document.')
    } finally {
      setBusy('')
    }
  }

  async function remove() {
    if (!doc || !window.confirm(`Delete ${doc.filename} and its ${plural(doc.run_count, 'run')}? This can't be undone.`)) return
    setBusy('delete')
    try {
      await deleteDocument(doc.id)
      onDeleted()
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'Could not delete the document.')
      setBusy('')
    }
  }

  const back = (
    <button onClick={onBack} className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-800">
      <ArrowLeft size={14} /> Back to documents
    </button>
  )
  if (loadError) return <div>{back}<p role="alert" className="mt-6 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{loadError}</p></div>
  if (!doc) return <div>{back}<div className="mt-6 h-64 animate-pulse rounded-2xl bg-slate-100" /></div>

  const now = new Date()
  const rows = latestRunPerParser(doc.runs, PARSERS.map((p) => p.id))
  const latestIds = rows.flatMap((row) => (row.latest ? [row.latest.id] : []))
  const recRows = rec?.rows ?? []
  const typeLabel = docTypeLabel(rec?.doctype ?? null, doc.extension)

  return (
    <div>
      {back}
      <div className="mt-4 flex flex-col gap-5 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm sm:flex-row sm:p-6">
        <Thumbnail doc={doc} className="h-48 w-full shrink-0 rounded-xl border border-slate-200 sm:w-40" />
        <div className="min-w-0 flex-1">
          <h1 className="break-all text-2xl font-bold tracking-tight text-slate-950">{doc.filename}</h1>
          <p className="mt-2 text-xs text-slate-500">
            {facts(doc)}{doc.page_count != null && ` · ${formatBytes(doc.size_bytes)}`} · {plural(doc.run_count, 'run')}
          </p>
          {typeLabel && <p className="mt-1 text-xs font-medium text-slate-600">{typeLabel}</p>}
          <p className="mt-1 text-xs text-slate-400">Added {formatRunTime(doc.created_at, now)} · Last run {formatRunTime(doc.last_run_at, now)}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button onClick={() => withFile('run', onRun)} disabled={!!busy} className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50">
              <Play size={13} fill="currentColor" /> {busy === 'run' ? 'Loading…' : 'Run'}
            </button>
            <button onClick={() => withFile('compare', onCompare)} disabled={!!busy} className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50">
              <Columns2 size={13} /> {busy === 'compare' ? 'Loading…' : 'Compare'}
            </button>
            <a href={documentFileUrl(doc.id)} className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
              <Download size={13} /> Download original
            </a>
            <button onClick={remove} disabled={!!busy} className="inline-flex items-center gap-2 rounded-lg border border-rose-200 bg-white px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50">
              <Trash2 size={13} /> Delete
            </button>
          </div>
          {actionError && <p role="alert" className="mt-3 text-xs text-rose-600">{actionError}</p>}
        </div>
      </div>

      <RecommendationCard documentId={doc.id} rec={rec} error={recError} />

      <section className="mt-6 rounded-2xl border border-slate-200/80 bg-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div>
            <h2 className="text-sm font-bold text-slate-900">How the parsers did</h2>
            <p className="mt-1 text-xs text-slate-500">Each parser's latest successful run on this document.</p>
          </div>
          <button
            disabled={latestIds.length < 2}
            title={latestIds.length < 2 ? 'Needs successful runs from at least 2 parsers.' : 'Show the latest runs side by side'}
            onClick={() => onCompareRuns(latestIds, doc.id)}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Columns2 size={13} /> Compare latest runs
          </button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-xs">
            <thead className="bg-slate-50 text-[11px] text-slate-500">
              <tr>
                <th className="px-5 py-2.5 text-left font-semibold">Parser</th>
                <th className="px-3 py-2.5 text-right font-semibold">Time</th>
                <th className="px-3 py-2.5 text-right font-semibold">Boxes</th>
                <th className="px-3 py-2.5 text-right font-semibold">Tables</th>
                <th className="px-3 py-2.5 text-right font-semibold">Characters</th>
                <th className="px-3 py-2.5 text-right font-semibold" title="How much of this run's text the other parsers also read">Agreement</th>
                <th className="px-3 py-2.5 text-right font-semibold" title="List-price estimate; edit backend/costs.py">≈ Cost/page</th>
                <th className="px-5 py-2.5 text-right font-semibold">Runs</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map(({ parserId, latest, runCount }) => {
                const info = PARSERS.find((p) => p.id === parserId)!
                const recRow = recRows.find((r) => r.parser_id === parserId)
                const agreement = latest && recRow?.run_id === latest.id ? recRow.agreement : null
                return (
                  <tr key={parserId} onClick={latest ? () => onOpenRun(latest.id) : undefined} className={latest ? 'cursor-pointer hover:bg-indigo-50/40' : ''}>
                    <td className="px-5 py-2.5">
                      <span className="inline-flex items-center gap-2 font-medium text-slate-800">
                        <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: info.color }} /> {info.name}
                      </span>
                    </td>
                    {latest ? (
                      <>
                        <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums text-slate-700">
                          {latest.latency_seconds == null ? '—' : `${latest.latency_seconds.toFixed(2)}s`}
                          {latest.cold_start && <span title="Includes model loading (first run)" className="ml-1.5 rounded bg-slate-100 px-1 py-0.5 text-[9px] font-semibold uppercase text-slate-500">cold</span>}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums text-slate-700">{boxesLabel(latest)}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-700">{latest.table_count ?? '—'}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-700">{latest.output_characters.toLocaleString()}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-700">{formatAgreement(agreement)}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-700">{recRow ? formatCost(recRow.cost_per_page) : '—'}</td>
                      </>
                    ) : (
                      <td colSpan={6} className="px-3 py-2.5 text-right text-slate-400">{runCount ? 'No successful run' : 'Not run'}</td>
                    )}
                    <td className="px-5 py-2.5 text-right tabular-nums text-slate-700">{runCount}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="mt-6 rounded-2xl border border-slate-200/80 bg-white shadow-sm">
        <h2 className="border-b border-slate-100 px-5 py-4 text-sm font-bold text-slate-900">All runs</h2>
        <ul className="divide-y divide-slate-100">
          {doc.runs.map((run) => (
            <li key={run.id}>
              <button onClick={() => onOpenRun(run.id)} className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-5 py-2.5 text-left text-xs hover:bg-indigo-50/40">
                <span className="w-28 text-slate-500">{formatRunTime(run.created_at, now)}</span>
                <span className="inline-flex w-36 items-center gap-2 font-medium text-slate-800">
                  <span className="h-2 w-2 rounded-full" style={{ backgroundColor: PARSERS.find((p) => p.id === run.parser_id)?.color ?? '#94a3b8' }} />
                  {run.parser_name}
                </span>
                <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${STATUS_STYLE[run.status]}`}>{STATUS_LABEL[run.status]}</span>
                <span className="ml-auto tabular-nums text-slate-600">{run.latency_seconds == null ? '—' : `${run.latency_seconds.toFixed(2)}s`}</span>
                <span className="w-24 text-right tabular-nums text-slate-600">{boxesLabel(run)}</span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}

/** The document library: every document that has been run, plus samples not run yet. */
export default function DocumentsView({ onRun, onCompare, onOpenRun }: DocumentsViewProps) {
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [format, setFormat] = useState('')
  const [knownFormats, setKnownFormats] = useState<string[]>([])
  const [reloadToken, setReloadToken] = useState(0)
  const [library, setLibrary] = useState<Library | null>(null)
  const [samples, setSamples] = useState<SampleDocument[]>([])
  const [openDocId, setOpenDocId] = useState<string | null>(null)
  const [comparing, setComparing] = useState<{ runIds: number[]; documentId: string } | null>(null)
  const [menuFor, setMenuFor] = useState<string | null>(null)
  const [busy, setBusy] = useState('')
  const [actionError, setActionError] = useState('')
  const uploadRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(search.trim()), 250)
    return () => window.clearTimeout(timer)
  }, [search])

  const libraryKey = `${debouncedSearch}|${format}|${reloadToken}`

  useEffect(() => {
    let cancelled = false
    const key = `${debouncedSearch}|${format}|${reloadToken}`
    listDocuments(debouncedSearch || undefined, format || undefined)
      .then(({ documents, total_bytes }) => {
        if (cancelled) return
        setLibrary({ key, documents, totalBytes: total_bytes, error: '' })
        // Format options come from unfiltered results, so picking one doesn't hide the others.
        if (!format && !debouncedSearch) setKnownFormats([...new Set(documents.map((d) => d.extension))].sort())
      })
      .catch((e) => {
        if (!cancelled) setLibrary({ key, documents: [], totalBytes: 0, error: e instanceof Error ? e.message : 'Could not load the documents.' })
      })
    return () => { cancelled = true }
  }, [debouncedSearch, format, reloadToken])

  useEffect(() => {
    let cancelled = false
    // Samples are optional extras: if the list can't load, the section stays hidden.
    listSamples()
      .then((all) => { if (!cancelled) setSamples(all.filter((s) => !s.in_library)) })
      .catch(() => { if (!cancelled) setSamples([]) })
    return () => { cancelled = true }
  }, [reloadToken])

  const loading = library?.key !== libraryKey
  const documents = library?.documents ?? []
  const filtered = !!(debouncedSearch || format)

  function reload() {
    setReloadToken((n) => n + 1)
  }

  async function load(label: string, fetchFile: () => Promise<File>, onFile: (file: File) => void) {
    setBusy(label)
    setActionError('')
    try {
      onFile(await fetchFile())
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'Could not load the document.')
    } finally {
      setBusy('')
    }
  }

  async function remove(doc: DocumentSummary) {
    setMenuFor(null)
    if (!window.confirm(`Delete ${doc.filename} and its ${plural(doc.run_count, 'run')}? This can't be undone.`)) return
    setActionError('')
    try {
      await deleteDocument(doc.id)
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'Could not delete the document.')
    }
    reload()
  }

  if (comparing) {
    return (
      <SavedComparison
        runIds={comparing.runIds}
        documentId={comparing.documentId}
        onBack={() => setComparing(null)}
        onOpenRun={onOpenRun}
      />
    )
  }

  if (openDocId) {
    return (
      <DocumentDetailPanel
        key={openDocId}
        documentId={openDocId}
        onBack={() => setOpenDocId(null)}
        onRun={onRun}
        onCompare={onCompare}
        onOpenRun={onOpenRun}
        onCompareRuns={(runIds, documentId) => setComparing({ runIds, documentId })}
        onDeleted={() => { setOpenDocId(null); reload() }}
      />
    )
  }

  const button = 'inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[11px] font-semibold disabled:opacity-50'

  return (
    <div>
      <div className="mb-6 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-indigo-700">
            <FolderOpen size={12} /> Document library
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-950">Documents</h1>
          <p className="mt-2 text-sm text-slate-500">
            {library && !library.error
              ? `${plural(documents.length, 'document')} · ${formatBytes(library.totalBytes)} stored`
              : 'Every document you run is kept here with its results.'}
          </p>
        </div>
        <div>
          <input
            ref={uploadRef}
            type="file"
            hidden
            onChange={(e) => {
              const picked = e.target.files?.[0]
              e.target.value = ''
              if (picked) onRun(picked)
            }}
          />
          <button onClick={() => uploadRef.current?.click()} className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-700">
            <UploadCloud size={14} /> Upload
          </button>
          <p className="mt-1.5 text-[10px] text-slate-400">Opens Benchmark; kept here once it's run.</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <label className="relative min-w-[220px] flex-1">
          <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by file name"
            aria-label="Search documents by file name"
            className="w-full rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-3 text-xs outline-none focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100"
          />
        </label>
        <select aria-label="Filter by format" value={format} onChange={(e) => setFormat(e.target.value)} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs">
          <option value="">All formats</option>
          {[...new Set([...knownFormats, ...(format ? [format] : [])])].map((ext) => <option key={ext} value={ext}>{formatLabel(ext)}</option>)}
        </select>
        {filtered && (
          <button onClick={() => { setSearch(''); setDebouncedSearch(''); setFormat('') }} className="inline-flex items-center gap-1 rounded-lg px-2 py-2 text-xs font-semibold text-slate-500 hover:text-slate-800">
            <X size={13} /> Clear
          </button>
        )}
      </div>
      {actionError && <p role="alert" className="mt-3 text-xs text-rose-600">{actionError}</p>}

      {library?.error && !loading ? (
        <div role="alert" className="mt-5 flex items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          {library.error}
          <button onClick={reload} className="rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs font-semibold">Try again</button>
        </div>
      ) : loading && !library ? (
        <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2].map((n) => <div key={n} className="h-72 animate-pulse rounded-2xl bg-slate-100" />)}
        </div>
      ) : !documents.length ? (
        <section className="mt-5 rounded-2xl border border-dashed border-slate-300 bg-white/70 px-5 py-10 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-500"><FolderOpen size={22} /></div>
          <p className="mt-4 text-sm font-semibold text-slate-800">
            {filtered ? 'No documents match these filters.' : 'No documents yet. Run a parser and the document will be kept here.'}
          </p>
        </section>
      ) : (
        <>
          {menuFor && <button aria-label="Close menu" className="fixed inset-0 z-10 cursor-default" onClick={() => setMenuFor(null)} />}
          <div className={`mt-5 grid grid-cols-1 gap-4 transition-opacity sm:grid-cols-2 xl:grid-cols-3 ${loading ? 'opacity-60' : ''}`}>
            {documents.map((doc) => (
              <article key={doc.id} className="flex flex-col overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-sm transition hover:border-indigo-200 hover:shadow-md">
                <button onClick={() => setOpenDocId(doc.id)} className="text-left" aria-label={`Open ${doc.filename}`}>
                  <Thumbnail doc={doc} className="h-40 border-b border-slate-100" />
                  <div className="px-4 pt-3">
                    <div className="truncate text-sm font-semibold text-slate-900" title={doc.filename}>{doc.filename}</div>
                    <div className="mt-1 text-[11px] text-slate-500">{facts(doc)}</div>
                    <div className="mt-2.5 flex items-center justify-between text-[11px] text-slate-500">
                      <span>{plural(doc.run_count, 'run')} · {formatRunTime(doc.last_run_at, new Date())}</span>
                      <ParserDots parserIds={doc.parser_ids} />
                    </div>
                  </div>
                </button>
                <div className="relative mt-auto flex items-center gap-2 px-4 pb-4 pt-3">
                  <button onClick={() => load(`run:${doc.id}`, () => documentFile(doc.id, doc.filename), onRun)} disabled={!!busy} className={`${button} bg-indigo-600 text-white hover:bg-indigo-700`}>
                    <Play size={12} fill="currentColor" /> {busy === `run:${doc.id}` ? 'Loading…' : 'Run'}
                  </button>
                  <button onClick={() => load(`compare:${doc.id}`, () => documentFile(doc.id, doc.filename), onCompare)} disabled={!!busy} className={`${button} border border-slate-200 text-slate-700 hover:bg-slate-50`}>
                    <Columns2 size={12} /> {busy === `compare:${doc.id}` ? 'Loading…' : 'Compare'}
                  </button>
                  <button aria-label={`More actions for ${doc.filename}`} onClick={() => setMenuFor(menuFor === doc.id ? null : doc.id)} className="ml-auto rounded-lg p-1.5 text-slate-500 hover:bg-slate-100">
                    <MoreHorizontal size={16} />
                  </button>
                  {menuFor === doc.id && (
                    <div className="absolute bottom-12 right-4 z-20 w-48 overflow-hidden rounded-xl border border-slate-200 bg-white py-1 text-xs shadow-lg">
                      <a href={documentFileUrl(doc.id)} onClick={() => setMenuFor(null)} className="flex items-center gap-2 px-3 py-2 text-slate-700 hover:bg-slate-50">
                        <Download size={13} /> Download original
                      </a>
                      <button onClick={() => remove(doc)} className="flex w-full items-center gap-2 px-3 py-2 text-left text-rose-700 hover:bg-rose-50">
                        <Trash2 size={13} /> Delete
                      </button>
                    </div>
                  )}
                </div>
              </article>
            ))}
          </div>
        </>
      )}

      {samples.length > 0 && (
        <section className="mt-8 rounded-2xl border border-slate-200/80 bg-white shadow-sm">
          <div className="border-b border-slate-100 px-5 py-4">
            <h2 className="text-sm font-bold text-slate-900">Sample documents</h2>
            <p className="mt-1 text-xs text-slate-500">In the project's documents/ folder and not run yet.</p>
          </div>
          <ul className="max-h-[420px] divide-y divide-slate-100 overflow-y-auto">
            {samples.map((sample) => (
              <li key={sample.path} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-2.5 text-xs">
                <span className="min-w-0 flex-1 truncate font-medium text-slate-800" title={sample.path}>{sample.filename}</span>
                <span className="w-28 text-slate-500">{formatLabel(sample.extension)} · {formatBytes(sample.size_bytes)}</span>
                <span className="w-32 truncate text-slate-400">{sample.category ?? ''}</span>
                <span className="flex gap-2">
                  <button onClick={() => load(`run:${sample.path}`, () => sampleFile(sample), onRun)} disabled={!!busy} className={`${button} bg-indigo-600 text-white hover:bg-indigo-700`}>
                    <Play size={12} fill="currentColor" /> {busy === `run:${sample.path}` ? 'Loading…' : 'Run'}
                  </button>
                  <button onClick={() => load(`compare:${sample.path}`, () => sampleFile(sample), onCompare)} disabled={!!busy} className={`${button} border border-slate-200 text-slate-700 hover:bg-slate-50`}>
                    <Columns2 size={12} /> Compare
                  </button>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
