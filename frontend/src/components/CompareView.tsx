import { useEffect, useRef, useState } from 'react'
import { Check, Cloud, Columns2, Cpu, Play, UploadCloud } from 'lucide-react'

import ComparisonResults from './ComparisonResults'
import FileDrop from './FileDrop'
import { fetchPages, isPageable, parseFile, savedRunIdOf, type PagesResult } from '../lib/api'
import type { CompareEntry } from '../lib/boxes'
import { runCompare } from '../lib/compare'
import { PARSERS, isReady, type ParserId } from '../lib/parsers'

type CompareViewProps = {
  file: File | null
  onSelectFile: (file: File | undefined) => void
  onClearFile: () => void
  /** Held by App so the choice survives page switches; starts local-only. */
  selected: Set<ParserId>
  /** Parsers this server can run; null offers them all. */
  ready: Set<ParserId> | null
  onSelectedChange: (next: Set<ParserId>) => void
  onOpenRun: (runId: number) => void
}

type Run = { id: number; file: File; parserIds: ParserId[] }

export default function CompareView({ file, onSelectFile, onClearFile, selected, onSelectedChange, ready, onOpenRun }: CompareViewProps) {
  const [run, setRun] = useState<Run | null>(null)
  const [entries, setEntries] = useState<Record<string, CompareEntry>>({})
  const [pages, setPages] = useState<{ file: File; result: PagesResult } | null>(null)
  const [pagesError, setPagesError] = useState('')
  const [running, setRunning] = useState(false)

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
  const currentEntries: CompareEntry[] = current
    ? current.parserIds.map((id) => entries[id] ?? { parserId: id, status: 'queued' })
    : []

  function toggleParser(id: ParserId) {
    const next = new Set(selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    onSelectedChange(next)
  }

  async function startRun() {
    if (!file || selected.size === 0) return

    const id = ++runIdRef.current
    const runFile = file
    const chosen = PARSERS.filter((p) => selected.has(p.id))
    const isCancelled = () => runIdRef.current !== id || fileRef.current !== runFile

    setRun({ id, file: runFile, parserIds: chosen.map((p) => p.id) })
    setEntries(Object.fromEntries(chosen.map((p) => [p.id, { parserId: p.id, status: 'queued' } as CompareEntry])))
    setRunning(true)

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
                ? { parserId, status: 'failed', error: update.error, runId: savedRunIdOf(update.cause) }
                : { parserId, status: 'running', startedAt: Date.now() },
        }))
      },
      isCancelled,
    )

    if (runIdRef.current === id) setRunning(false)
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
              <p className="mt-1 text-xs text-slate-500">Cloud parsers use credits, so they start unticked</p>
            </div>
          </div>
          <div className="space-y-2.5">
            {PARSERS.map((p) => {
              const on = selected.has(p.id)
              const available = isReady(p.id, ready)
              return (
                <button
                  key={p.id}
                  onClick={() => toggleParser(p.id)}
                  disabled={isRunning || !available}
                  aria-pressed={on}
                  className={`flex w-full items-center gap-3 rounded-xl border p-3.5 text-left transition disabled:opacity-60 ${on ? 'border-indigo-300 bg-indigo-50/70 ring-1 ring-indigo-100' : 'border-slate-200 hover:border-slate-300 hover:bg-slate-50'}`}
                >
                  <span className="h-3 w-3 rounded-full" style={{ backgroundColor: p.color }} />
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-bold text-slate-800">{p.name}</div>
                    <div className="mt-1 text-[10px] text-slate-500">{available ? p.detail : 'Not available on this server'}</div>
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
        <ComparisonResults
          key={current.id}
          title={current.file.name}
          entries={currentEntries}
          pages={currentPages}
          pagesError={pagesError}
          pageable={pageable}
          onOpenRun={onOpenRun}
        />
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
