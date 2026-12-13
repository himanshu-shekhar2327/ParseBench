import { useEffect, useMemo, useState } from 'react'
import {
  ArrowDown, ArrowUp, Columns2, Download, History, Play, Search, Trash2, X,
} from 'lucide-react'

import RunDetail from './RunDetail'
import SavedComparison from './SavedComparison'
import { compareSelectionProblem, formatRunTime, type RunQuery, type RunSummary } from '../lib/library'
import { deleteRun, listRuns, runsCsvUrl } from '../lib/libraryApi'
import { PARSERS } from '../lib/parsers'

type RunsHistoryViewProps = {
  openRunId: number | null
  onOpenRunChange: (id: number | null) => void
  onRunAgain: (file: File, parserId: string) => void
  onOpenInCompare: (file: File) => void
  onGoToBenchmark: () => void
}

type SortKey = NonNullable<RunQuery['sort']>
type Page = { key: string; runs: RunSummary[]; total: number; error: string }

const PAGE_SIZE = 50
const STATUS_OPTIONS = [
  { value: '', label: 'All statuses' },
  { value: 'success', label: 'Success' },
  { value: 'partial', label: 'Partial' },
  { value: 'failed', label: 'Failed' },
  { value: 'timeout', label: 'Timed out' },
]

function parserColor(parserId: string) {
  return PARSERS.find((p) => p.id === parserId)?.color ?? '#94a3b8'
}

function StatusChip({ status }: { status: RunSummary['status'] }) {
  const styles = {
    success: ['bg-emerald-50 text-emerald-700', 'Success'],
    partial: ['bg-amber-50 text-amber-700', 'Partial'],
    failed: ['bg-rose-50 text-rose-700', 'Failed'],
    timeout: ['bg-amber-50 text-amber-700', 'Timed out'],
  } as const
  const [className, label] = styles[status]
  return <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${className}`}>{label}</span>
}

/** Every saved run, newest first, with search, filters, sorting, compare and delete. */
export default function RunsHistoryView({ openRunId, onOpenRunChange, onRunAgain, onOpenInCompare, onGoToBenchmark }: RunsHistoryViewProps) {
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [parser, setParser] = useState('')
  const [status, setStatus] = useState('')
  const [sort, setSort] = useState<SortKey>('created_at')
  const [order, setOrder] = useState<'asc' | 'desc'>('desc')
  const [reloadToken, setReloadToken] = useState(0)
  const [page, setPage] = useState<Page | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)
  const [actionError, setActionError] = useState('')
  const [selected, setSelected] = useState<Map<number, RunSummary>>(() => new Map())
  const [comparing, setComparing] = useState<{ runIds: number[]; documentId: string } | null>(null)

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(search.trim()), 250)
    return () => window.clearTimeout(timer)
  }, [search])

  const query = useMemo<RunQuery>(() => ({
    q: debouncedSearch || undefined,
    parser: parser || undefined,
    status: status || undefined,
    sort,
    order,
  }), [debouncedSearch, parser, status, sort, order])
  const queryKey = `${JSON.stringify(query)}#${reloadToken}`

  useEffect(() => {
    let cancelled = false
    const key = `${JSON.stringify(query)}#${reloadToken}`
    listRuns({ ...query, limit: PAGE_SIZE, offset: 0 })
      .then(({ runs, total }) => { if (!cancelled) setPage({ key, runs, total, error: '' }) })
      .catch((e) => {
        if (!cancelled) setPage({ key, runs: [], total: 0, error: e instanceof Error ? e.message : 'Could not load the runs.' })
      })
    return () => { cancelled = true }
  }, [query, reloadToken])

  const loading = page?.key !== queryKey
  const runs = page?.runs ?? []
  const filtered = !!(query.q || query.parser || query.status)
  const selectedRuns = [...selected.values()]
  const problem = compareSelectionProblem(selectedRuns)

  function reload() {
    setReloadToken((n) => n + 1)
  }

  function toggleSort(key: SortKey) {
    if (sort === key) setOrder(order === 'desc' ? 'asc' : 'desc')
    else { setSort(key); setOrder('desc') }
  }

  function toggleSelected(run: RunSummary) {
    setSelected((current) => {
      const next = new Map(current)
      if (next.has(run.id)) next.delete(run.id)
      else next.set(run.id, run)
      return next
    })
  }

  function clearFilters() {
    setSearch('')
    setDebouncedSearch('')
    setParser('')
    setStatus('')
  }

  async function loadMore() {
    if (!page) return
    setLoadingMore(true)
    setActionError('')
    try {
      const next = await listRuns({ ...query, limit: PAGE_SIZE, offset: page.runs.length })
      setPage((current) => {
        if (!current || current.key !== page.key) return current
        const seen = new Set(current.runs.map((r) => r.id))
        return { ...current, runs: [...current.runs, ...next.runs.filter((r) => !seen.has(r.id))], total: next.total }
      })
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'Could not load more runs.')
    } finally {
      setLoadingMore(false)
    }
  }

  async function deleteSelected() {
    const count = selected.size
    if (!count || !window.confirm(`Delete ${count} run${count === 1 ? '' : 's'}? A document whose last run is deleted is removed too.`)) return
    setActionError('')
    const results = await Promise.allSettled([...selected.keys()].map((id) => deleteRun(id)))
    const failed = results.filter((r) => r.status === 'rejected').length
    if (failed) setActionError(`${failed} of ${count} runs could not be deleted.`)
    setSelected(new Map())
    reload()
  }

  if (openRunId != null) {
    return (
      <RunDetail
        key={openRunId}
        runId={openRunId}
        onBack={() => onOpenRunChange(null)}
        onRunAgain={onRunAgain}
        onOpenInCompare={onOpenInCompare}
        onDeleted={() => {
          setSelected((current) => {
            const next = new Map(current)
            next.delete(openRunId)
            return next
          })
          onOpenRunChange(null)
          reload()
        }}
      />
    )
  }

  if (comparing) {
    return (
      <SavedComparison
        runIds={comparing.runIds}
        documentId={comparing.documentId}
        onBack={() => setComparing(null)}
        onOpenRun={onOpenRunChange}
      />
    )
  }

  const now = new Date()
  const sortHeader = (key: SortKey, label: string, align = 'text-left') => (
    <th className={`px-3 py-2.5 ${align}`}>
      <button onClick={() => toggleSort(key)} className={`inline-flex items-center gap-1 font-semibold ${sort === key ? 'text-indigo-700' : 'hover:text-slate-700'}`}>
        {label}
        {sort === key && (order === 'desc' ? <ArrowDown size={12} /> : <ArrowUp size={12} />)}
      </button>
    </th>
  )

  return (
    <div>
      <div className="mb-6 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-indigo-700">
            <History size={12} /> Saved on this computer
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-950">Runs history</h1>
          <p className="mt-2 text-sm text-slate-500">Every parse is saved with its output and boxes, including failed and timed-out runs.</p>
        </div>
        <a href={runsCsvUrl(query)} download className="inline-flex items-center gap-2 self-start rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 sm:self-auto">
          <Download size={14} /> Export CSV
        </a>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <label className="relative min-w-[220px] flex-1">
          <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by file name"
            aria-label="Search runs by file name"
            className="w-full rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-3 text-xs outline-none focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100"
          />
        </label>
        <select aria-label="Filter by parser" value={parser} onChange={(e) => setParser(e.target.value)} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs">
          <option value="">All parsers</option>
          {PARSERS.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <select aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs">
          {STATUS_OPTIONS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
        {filtered && (
          <button onClick={clearFilters} className="inline-flex items-center gap-1 rounded-lg px-2 py-2 text-xs font-semibold text-slate-500 hover:text-slate-800">
            <X size={13} /> Clear
          </button>
        )}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3">
        <span className="text-xs text-slate-500">
          {selected.size ? `${selected.size} selected` : page && !page.error ? `${page.total.toLocaleString()} run${page.total === 1 ? '' : 's'}` : ' '}
        </span>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <span className="text-[11px] text-slate-400">{problem}</span>
          <button
            disabled={!!problem}
            title={problem ?? 'Show these runs side by side'}
            onClick={() => setComparing({ runIds: selectedRuns.map((r) => r.id), documentId: selectedRuns[0].document_id })}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Columns2 size={13} /> Compare selected
          </button>
          <button
            disabled={!selected.size}
            onClick={deleteSelected}
            className="inline-flex items-center gap-2 rounded-lg border border-rose-200 px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Trash2 size={13} /> Delete selected
          </button>
          {selected.size > 0 && (
            <button onClick={() => setSelected(new Map())} className="text-xs font-semibold text-slate-500 hover:text-slate-800">Clear selection</button>
          )}
        </div>
      </div>
      {actionError && <p role="alert" className="mt-3 text-xs text-rose-600">{actionError}</p>}

      {page?.error && !loading ? (
        <div role="alert" className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          {page.error}
          <button onClick={reload} className="rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs font-semibold">Try again</button>
        </div>
      ) : loading && !page ? (
        <div className="mt-4 h-64 animate-pulse rounded-2xl bg-slate-100" />
      ) : !runs.length ? (
        <section className="mt-4 rounded-2xl border border-dashed border-slate-300 bg-white/70 px-5 py-12 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-500"><History size={22} /></div>
          {filtered ? (
            <>
              <h2 className="mt-4 text-sm font-bold text-slate-800">No runs match these filters</h2>
              <button onClick={clearFilters} className="mt-4 rounded-lg border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">Clear filters</button>
            </>
          ) : (
            <>
              <h2 className="mt-4 text-sm font-bold text-slate-800">No runs yet</h2>
              <p className="mx-auto mt-2 max-w-md text-xs leading-5 text-slate-500">Run a parser on the Benchmark or Compare page and it will be saved here automatically.</p>
              <button onClick={onGoToBenchmark} className="mt-4 inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700">
                <Play size={13} fill="currentColor" /> Go to Benchmark
              </button>
            </>
          )}
        </section>
      ) : (
        <div className={`mt-4 overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm transition-opacity ${loading ? 'opacity-60' : ''}`}>
          <table className="w-full min-w-[760px] text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] text-slate-500">
              <tr>
                <th className="w-10 px-3 py-2.5"><span className="sr-only">Select</span></th>
                {sortHeader('created_at', 'When')}
                <th className="px-3 py-2.5 text-left font-semibold">Document</th>
                <th className="px-3 py-2.5 text-left font-semibold">Parser</th>
                <th className="px-3 py-2.5 text-left font-semibold">Status</th>
                {sortHeader('latency', 'Time', 'text-right')}
                {sortHeader('boxes', 'Boxes', 'text-right')}
                <th className="px-3 py-2.5 text-right font-semibold">Tables</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {runs.map((run) => (
                <tr key={run.id} onClick={() => onOpenRunChange(run.id)} className={`cursor-pointer hover:bg-indigo-50/40 ${selected.has(run.id) ? 'bg-indigo-50/60' : ''}`}>
                  <td className="px-3 py-2.5" onClick={(e) => e.stopPropagation()}>
                    <input
                      type="checkbox"
                      aria-label={`Select run ${run.id}`}
                      checked={selected.has(run.id)}
                      onChange={() => toggleSelected(run)}
                      className="h-3.5 w-3.5 accent-indigo-600"
                    />
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-slate-500" title={new Date(run.created_at).toLocaleString()}>{formatRunTime(run.created_at, now)}</td>
                  <td className="max-w-[260px] truncate px-3 py-2.5 font-medium text-slate-800" title={run.filename}>{run.filename}</td>
                  <td className="whitespace-nowrap px-3 py-2.5">
                    <span className="inline-flex items-center gap-2 text-slate-700">
                      <span className="h-2 w-2 rounded-full" style={{ backgroundColor: parserColor(run.parser_id) }} />
                      {run.parser_name}
                    </span>
                  </td>
                  <td className="px-3 py-2.5"><StatusChip status={run.status} /></td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums text-slate-700">
                    {run.latency_seconds == null ? '—' : `${run.latency_seconds.toFixed(2)}s`}
                    {run.cold_start && <span title="Includes model loading" className="ml-1.5 rounded bg-slate-100 px-1 py-0.5 text-[9px] font-semibold uppercase text-slate-500">cold</span>}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums text-slate-700">
                    {run.box_count ? `${run.box_count.toLocaleString()} ${run.box_level ?? ''}${run.box_level && run.box_count !== 1 ? 's' : ''}` : '—'}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums text-slate-700">{run.table_count ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {page && runs.length < page.total && (
            <div className="border-t border-slate-100 p-3 text-center">
              <button onClick={loadMore} disabled={loadingMore} className="rounded-lg border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50">
                {loadingMore ? 'Loading…' : `Load more (${(page.total - runs.length).toLocaleString()} left)`}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
