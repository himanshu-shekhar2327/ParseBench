import { useEffect, useRef, useState } from 'react'
import {
  Check, ChevronLeft, ChevronRight, Cloud, Columns2, Cpu, FileText,
  ImageDown, Play, ScanSearch, TriangleAlert, Trophy, UploadCloud, Zap,
} from 'lucide-react'

import BoxViewer from './BoxViewer'
import FileDrop from './FileDrop'
import { fetchPages, isPageable, parseFile, type PagesResult, type ParseResult } from '../lib/api'
import {
  BADGE_LABELS,
  LEVEL_ORDER,
  computeBadges,
  countByLevel,
  defaultLevel,
  finestCount,
  type Badge,
  type CompareEntry,
} from '../lib/boxes'
import { runCompare } from '../lib/compare'
import { exportComparisonPng } from '../lib/exportImage'
import { PARSERS, type ParserId, type ParserInfo } from '../lib/parsers'

type CompareViewProps = {
  file: File | null
  onSelectFile: (file: File | undefined) => void
  onClearFile: () => void
}

type Run = { id: number; file: File; parserIds: ParserId[] }

const BADGE_ICONS: Record<Badge, typeof Zap> = {
  fastest: Zap,
  most_boxes: ScanSearch,
  most_text: FileText,
}

function boxLevels(result: ParseResult): string {
  const counts = countByLevel(result.boxes)
  const parts = LEVEL_ORDER.filter((level) => counts[level]).map((level) => `${counts[level]!.toLocaleString()} ${level}`)
  return parts.length ? parts.join(' · ') : 'None'
}

function stem(filename: string) {
  return filename.replace(/\.[^.]+$/, '')
}

function BadgeChips({ badges }: { badges: Badge[] }) {
  if (badges.length === 0) return null
  return (
    <div className="flex flex-wrap gap-1">
      {badges.map((badge) => {
        const Icon = BADGE_ICONS[badge]
        return (
          <span key={badge} className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-bold text-amber-800 ring-1 ring-amber-200">
            <Icon size={11} /> {BADGE_LABELS[badge]}
          </span>
        )
      })}
    </div>
  )
}

function StatusChip({ entry }: { entry: CompareEntry }) {
  switch (entry.status) {
    case 'queued':
      return <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-500">Queued</span>
    case 'running':
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700">
          <span className="h-2.5 w-2.5 animate-spin rounded-full border-2 border-indigo-200 border-t-indigo-600" /> Running
        </span>
      )
    case 'done':
      return <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700"><Check size={11} /> Done</span>
    case 'failed':
      return <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-[10px] font-semibold text-rose-700"><TriangleAlert size={11} /> Failed</span>
  }
}

function ParserCard({
  info, entry, badges, pages, pageable, page, onPageChange,
}: {
  info: ParserInfo
  entry: CompareEntry
  badges: Badge[]
  pages: PagesResult | null
  pageable: boolean
  page: number
  onPageChange: (page: number) => void
}) {
  const result = entry.result

  return (
    <article className="flex flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="h-1.5" style={{ backgroundColor: info.color }} />
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl" style={{ backgroundColor: `${info.color}22`, color: info.chartColor }}>
              {info.execution === 'local' ? <Cpu size={17} /> : <Cloud size={17} />}
            </span>
            <div>
              <h3 className="text-sm font-bold text-slate-900">{info.name}</h3>
              <p className="text-[10px] text-slate-500">{info.execution === 'local' ? 'Runs locally' : 'Cloud API'}</p>
            </div>
          </div>
          <StatusChip entry={entry} />
        </div>

        <BadgeChips badges={badges} />

        {result && (
          <div className="grid grid-cols-3 gap-2 rounded-xl bg-slate-50 p-3">
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400">Latency</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-slate-900">{result.latency_seconds.toFixed(2)}s</div>
              {result.cold_start && <div className="text-[10px] leading-3 text-amber-700">Includes model loading (first run)</div>}
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400">Boxes</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-slate-900">{finestCount(result).count.toLocaleString()}</div>
              {finestCount(result).level && <div className="text-[10px] leading-3 text-slate-500">{finestCount(result).level} level</div>}
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400">Characters</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-slate-900">{result.output_characters.toLocaleString()}</div>
            </div>
          </div>
        )}

        {entry.status === 'failed' && (
          <p className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs leading-5 text-rose-700">{entry.error}</p>
        )}
        {entry.status === 'queued' && (
          <p className="text-xs text-slate-500">
            {info.execution === 'local' ? 'Waiting for the other local parser: local parsers run one at a time.' : 'Starting…'}
          </p>
        )}
        {entry.status === 'running' && <div className="h-40 animate-pulse rounded-xl bg-slate-100" />}

        {result && pageable && pages && (
          <BoxViewer
            compact
            pages={pages.pages}
            boxes={result.boxes}
            levels={result.box_levels}
            note={result.boxes_note}
            page={page}
            onPageChange={onPageChange}
          />
        )}
        {result && pageable && !pages && <div className="h-40 animate-pulse rounded-xl bg-slate-100" />}
        {result && !pageable && <p className="text-xs text-slate-500">Bounding boxes need a PDF or image.</p>}
      </div>
    </article>
  )
}

export default function CompareView({ file, onSelectFile, onClearFile }: CompareViewProps) {
  const [selected, setSelected] = useState<Set<ParserId>>(() => new Set(PARSERS.map((p) => p.id)))
  const [run, setRun] = useState<Run | null>(null)
  const [entries, setEntries] = useState<Record<string, CompareEntry>>({})
  const [pages, setPages] = useState<{ file: File; result: PagesResult } | null>(null)
  const [pagesError, setPagesError] = useState('')
  const [running, setRunning] = useState(false)
  const [page, setPage] = useState(1)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState('')

  // The latest file, read by in-flight runs to drop results for an old file.
  const fileRef = useRef(file)
  const runIdRef = useRef(0)
  useEffect(() => {
    fileRef.current = file
  }, [file])

  const current = run && run.file === file ? run : null
  const currentPages = current && pages?.file === current.file ? pages.result : null
  const pageable = !!current && isPageable(current.file.name)
  const isRunning = running && !!current
  const currentEntries = current ? current.parserIds.map((id) => entries[id]).filter(Boolean) : []
  const badges = computeBadges(currentEntries)
  const finished = currentEntries.filter((e) => e.status === 'done' && e.result)
  const pageCount = currentPages?.pages.length ?? 0

  function toggleParser(id: ParserId) {
    setSelected((now) => {
      const next = new Set(now)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  async function startRun() {
    if (!file || selected.size === 0) return

    const id = ++runIdRef.current
    const runFile = file
    const chosen = PARSERS.filter((p) => selected.has(p.id))
    const isCancelled = () => runIdRef.current !== id || fileRef.current !== runFile

    setRun({ id, file: runFile, parserIds: chosen.map((p) => p.id) })
    setEntries(Object.fromEntries(chosen.map((p) => [p.id, { parserId: p.id, status: 'queued' } as CompareEntry])))
    setPage(1)
    setRunning(true)
    setExportError('')

    if (isPageable(runFile.name) && pages?.file !== runFile) {
      setPagesError('')
      fetchPages(runFile)
        .then((result) => { if (!isCancelled()) setPages({ file: runFile, result }) })
        .catch((e) => { if (!isCancelled()) setPagesError(e instanceof Error ? e.message : 'Could not render the pages.') })
    }

    await runCompare(
      chosen.map((p) => ({ id: p.id, execution: p.execution })),
      (parserId) => parseFile(parserId, runFile),
      (parserId, update) => {
        setEntries((now) => ({
          ...now,
          [parserId]:
            update.status === 'done'
              ? { parserId, status: 'done', result: update.value }
              : update.status === 'failed'
                ? { parserId, status: 'failed', error: update.error }
                : { parserId, status: 'running' },
        }))
      },
      isCancelled,
    )

    if (runIdRef.current === id) setRunning(false)
  }

  async function exportImage() {
    if (!current || !currentPages) return
    const pageImage = currentPages.pages.find((p) => p.page === page)
    if (!pageImage) return

    const panels = finished.map((entry) => {
      const info = PARSERS.find((p) => p.id === entry.parserId)!
      const result = entry.result!
      const level = defaultLevel(result.box_levels)
      const boxes = result.boxes.filter((b) => b.page === page && b.level === level)
      return {
        title: info.name,
        subtitle: `${result.latency_seconds.toFixed(2)} s${result.cold_start ? ' (first run)' : ''} · ${boxes.length} ${level ?? ''} boxes on this page`,
        color: info.color,
        page: pageImage,
        boxes,
      }
    })

    setExporting(true)
    setExportError('')
    try {
      await exportComparisonPng(
        panels,
        `ParseBench · ${current.file.name} · page ${page}`,
        `${stem(current.file.name)}-comparison-page-${page}.png`,
      )
    } catch (e) {
      setExportError(e instanceof Error ? e.message : 'Export failed.')
    } finally {
      setExporting(false)
    }
  }

  return (
    <>
      <div className="mb-8 flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
        <div>
          <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-indigo-700">
            <Columns2 size={12} /> Side-by-side
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-950 sm:text-[34px]">Compare parsers</h1>
          <p className="mt-2 max-w-xl text-sm leading-6 text-slate-500">
            Run several parsers on the same document and see their bounding boxes, speed and output next to each other.
          </p>
        </div>
        <button
          onClick={startRun}
          disabled={!file || selected.size === 0 || isRunning}
          className="inline-flex items-center justify-center gap-2 self-start rounded-xl bg-indigo-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/20 transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50 sm:self-auto"
        >
          {isRunning ? <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" /> : <Play size={15} fill="currentColor" />}
          {isRunning ? 'Comparing…' : `Run comparison${selected.size ? ` (${selected.size})` : ''}`}
        </button>
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_0.92fr]">
        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm sm:p-6">
          <div className="mb-5 flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><UploadCloud size={20} /></div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">Document</h2>
              <p className="mt-1 text-xs text-slate-500">PDFs and images get bounding boxes; Office files get text only</p>
            </div>
          </div>
          <FileDrop file={file} onSelect={onSelectFile} onClear={onClearFile} />
        </section>

        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm sm:p-6">
          <div className="mb-5 flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-50 text-violet-600"><Columns2 size={20} /></div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">Parsers to compare</h2>
              <p className="mt-1 text-xs text-slate-500">Untick cloud parsers to avoid spending credits</p>
            </div>
          </div>
          <div className="space-y-2.5">
            {PARSERS.map((p) => {
              const on = selected.has(p.id)
              return (
                <button
                  key={p.id}
                  onClick={() => toggleParser(p.id)}
                  disabled={isRunning}
                  aria-pressed={on}
                  className={`flex w-full items-center gap-3 rounded-xl border p-3.5 text-left transition disabled:opacity-60 ${on ? 'border-indigo-300 bg-indigo-50/70 ring-1 ring-indigo-100' : 'border-slate-200 hover:border-slate-300 hover:bg-slate-50'}`}
                >
                  <span className="h-3 w-3 rounded-full" style={{ backgroundColor: p.color }} />
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-bold text-slate-800">{p.name}</div>
                    <div className="mt-1 text-[10px] text-slate-500">{p.detail}</div>
                  </div>
                  {p.execution === 'cloud' ? (
                    <span className="inline-flex items-center gap-1 rounded-md bg-amber-50 px-2 py-1 text-[10px] font-semibold text-amber-700"><Cloud size={11} /> Uses credits</span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-1 text-[10px] font-semibold text-slate-600"><Cpu size={11} /> Local</span>
                  )}
                  <div className={`flex h-5 w-5 items-center justify-center rounded-md border ${on ? 'border-indigo-600 bg-indigo-600 text-white' : 'border-slate-300 text-transparent'}`}><Check size={12} /></div>
                </button>
              )
            })}
          </div>
          <p className="mt-4 text-[10px] leading-5 text-slate-400">
            Cloud parsers run in parallel. Local parsers run one at a time so they don't slow each other down; their times never include waiting.
          </p>
        </section>
      </div>

      {current ? (
        <section className="mt-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-slate-900">Results</h2>
              <p className="mt-1 text-xs text-slate-500">{current.file.name}</p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {pageCount > 1 && (
                <div className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white p-0.5">
                  <button aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)} className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30"><ChevronLeft size={15} /></button>
                  <span className="px-1 text-[11px] font-semibold tabular-nums text-slate-700">Page {page} of {pageCount}</span>
                  <button aria-label="Next page" disabled={page >= pageCount} onClick={() => setPage(page + 1)} className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30"><ChevronRight size={15} /></button>
                </div>
              )}
              {pageable && (
                <button
                  onClick={exportImage}
                  disabled={exporting || finished.length === 0 || !currentPages}
                  className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-700 disabled:opacity-40"
                >
                  <ImageDown size={14} /> {exporting ? 'Exporting…' : 'Export comparison image'}
                </button>
              )}
            </div>
          </div>

          {currentPages?.note && <p className="text-[11px] font-medium text-amber-700">{currentPages.note}</p>}
          {pagesError && <p role="alert" className="text-xs text-rose-600">{pagesError}</p>}
          {exportError && <p role="alert" className="text-xs text-rose-600">{exportError}</p>}

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            {current.parserIds.map((id) => (
              <ParserCard
                key={id}
                info={PARSERS.find((p) => p.id === id)!}
                entry={entries[id] ?? { parserId: id, status: 'queued' }}
                badges={badges[id] ?? []}
                pages={currentPages}
                pageable={pageable}
                page={page}
                onPageChange={setPage}
              />
            ))}
          </div>

          {currentEntries.some((e) => e.status === 'done' || e.status === 'failed') && (
            <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
              <div className="flex items-center gap-2 border-b border-slate-100 px-5 py-4">
                <Trophy size={16} className="text-amber-600" />
                <h3 className="text-sm font-bold text-slate-900">Comparison</h3>
              </div>
              <table className="w-full min-w-[720px] text-left text-xs">
                <thead className="text-[10px] uppercase tracking-wider text-slate-400">
                  <tr>
                    {['Parser', 'Status', 'Latency', 'Boxes', 'Characters', 'Tables detected', 'Badges'].map((h) => (
                      <th key={h} className="px-5 py-3 font-semibold">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {currentEntries.map((entry) => {
                    const info = PARSERS.find((p) => p.id === entry.parserId)!
                    const r = entry.result
                    return (
                      <tr key={entry.parserId} className="text-slate-700">
                        <td className="px-5 py-3 font-semibold text-slate-900">
                          <span className="inline-flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: info.color }} />{info.name}</span>
                        </td>
                        <td className="px-5 py-3"><StatusChip entry={entry} /></td>
                        <td className="px-5 py-3 tabular-nums">
                          {r ? `${r.latency_seconds.toFixed(2)}s` : '—'}
                          {r?.cold_start && <span className="ml-1 text-[10px] text-amber-700">(first run)</span>}
                        </td>
                        <td className="px-5 py-3 tabular-nums">{r ? boxLevels(r) : '—'}</td>
                        <td className="px-5 py-3 tabular-nums">{r ? r.output_characters.toLocaleString() : '—'}</td>
                        <td className="px-5 py-3 tabular-nums">{r ? (r.table_count ?? 'Not available') : '—'}</td>
                        <td className="px-5 py-3"><BadgeChips badges={badges[entry.parserId] ?? []} /></td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : (
        <section className="mt-6 rounded-2xl border border-dashed border-slate-300 bg-white/70 px-5 py-9 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-500"><Columns2 size={22} /></div>
          <h2 className="mt-4 text-sm font-bold text-slate-800">Comparison results will appear here</h2>
          <p className="mx-auto mt-2 max-w-md text-xs leading-5 text-slate-500">
            Choose a document and the parsers to compare, then click Run comparison. Each card fills in as its parser finishes.
          </p>
        </section>
      )}
    </>
  )
}
