import { useEffect, useState } from 'react'
import { ArrowLeft, History } from 'lucide-react'

import ComparisonResults from './ComparisonResults'
import { ApiError, isPageable, type PagesResult } from '../lib/api'
import { formatRunTime, toCompareEntry, type SavedRun } from '../lib/library'
import { documentPages, getRun } from '../lib/libraryApi'

type SavedComparisonProps = {
  runIds: number[]
  documentId: string
  onBack: () => void
  onOpenRun: (id: number) => void
}

/** Saved runs of one document side by side. Nothing is re-run. */
export default function SavedComparison({ runIds, documentId, onBack, onOpenRun }: SavedComparisonProps) {
  const [runs, setRuns] = useState<SavedRun[] | null>(null)
  const [error, setError] = useState('')
  const [pages, setPages] = useState<PagesResult | null>(null)
  const [pagesError, setPagesError] = useState('')

  useEffect(() => {
    let cancelled = false
    Promise.all(runIds.map((id) => getRun(id)))
      .then((loaded) => {
        if (cancelled) return
        setRuns(loaded)
        if (loaded.length && isPageable(loaded[0].filename)) {
          documentPages(documentId)
            .then((result) => { if (!cancelled) setPages(result) })
            .catch((e) => { if (!cancelled) setPagesError(e instanceof Error ? e.message : 'Could not render the pages.') })
        }
      })
      .catch((e) => {
        if (cancelled) return
        setError(e instanceof ApiError && e.status === 404
          ? 'One of these runs no longer exists. It may have been deleted.'
          : e instanceof Error ? e.message : 'Could not load the runs.')
      })
    return () => { cancelled = true }
  }, [runIds, documentId])

  const now = new Date()

  return (
    <div>
      <button onClick={onBack} className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-800">
        <ArrowLeft size={14} /> Back
      </button>
      <div className="mt-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-indigo-700">
            <History size={12} /> Saved comparison
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-950">{runs?.[0]?.filename ?? 'Loading…'}</h1>
          <p className="mt-1 text-xs text-slate-500">These results come from saved runs. Nothing is re-run and no credits are spent.</p>
        </div>
      </div>

      {error && <p role="alert" className="mt-6 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{error}</p>}
      {!error && !runs && <div className="mt-6 h-48 animate-pulse rounded-2xl bg-slate-100" />}
      {runs && (
        <ComparisonResults
          title={runs[0].filename}
          entries={runs.map((run) => toCompareEntry(run, formatRunTime(run.created_at, now)))}
          pages={pages}
          pagesError={pagesError}
          pageable={isPageable(runs[0].filename)}
          onOpenRun={onOpenRun}
        />
      )}
    </div>
  )
}
