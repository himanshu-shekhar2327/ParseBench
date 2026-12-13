import { useState } from 'react'
import {
  Check, ChevronLeft, ChevronRight, Cloud, Cpu, ExternalLink, FileText,
  ImageDown, ScanSearch, TriangleAlert, Trophy, Zap,
} from 'lucide-react'

import BoxViewer from './BoxViewer'
import type { PagesResult, ParseResult } from '../lib/api'
import { entryRunId } from '../lib/library'
import {
  BADGE_LABELS,
  LEVEL_ORDER,
  computeBadges,
  countByLevel,
  defaultLevel,
  exportPanelSubtitle,
  finestCount,
  isPartial,
  type Badge,
  type CompareEntry,
} from '../lib/boxes'
import { SLOW_PARSE_NOTE, SLOW_PARSE_SECONDS, formatElapsed } from '../lib/elapsed'
import { exportComparisonPng } from '../lib/exportImage'
import { PARSERS, type ParserInfo } from '../lib/parsers'
import { useElapsedSeconds } from '../lib/useElapsed'

type ComparisonResultsProps = {
  /** File name, shown in the header and the PNG footer. */
  title: string
  /** Cards render in this order, keyed by entry.key ?? entry.parserId. */
  entries: CompareEntry[]
  pages: PagesResult | null
  pagesError: string
  pageable: boolean
  /** When set, cards of saved runs link to the run in history. */
  onOpenRun?: (runId: number) => void
}

const BADGE_ICONS: Record<Badge, typeof Zap> = {
  fastest: Zap,
  most_boxes: ScanSearch,
  most_text: FileText,
}

function entryKey(entry: CompareEntry): string {
  return entry.key ?? entry.parserId
}

function parserInfo(parserId: string): ParserInfo {
  return PARSERS.find((p) => p.id === parserId)!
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

function RunningChip({ startedAt }: { startedAt?: number }) {
  const elapsed = useElapsedSeconds(startedAt)
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold tabular-nums text-indigo-700">
      <span className="h-2.5 w-2.5 animate-spin rounded-full border-2 border-indigo-200 border-t-indigo-600" />
      Running{startedAt ? ` ${formatElapsed(elapsed)}` : ''}
    </span>
  )
}

/** Shown on a card that has been running for SLOW_PARSE_SECONDS. */
function SlowNote({ startedAt }: { startedAt?: number }) {
  const elapsed = useElapsedSeconds(startedAt)
  if (!startedAt || elapsed < SLOW_PARSE_SECONDS) return null
  return <p role="status" className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-800">{SLOW_PARSE_NOTE}</p>
}

function StatusChip({ entry }: { entry: CompareEntry }) {
  switch (entry.status) {
    case 'queued':
      return <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-500">Queued</span>
    case 'running':
      return <RunningChip startedAt={entry.startedAt} />
    case 'done':
      if (entry.result && isPartial(entry.result)) {
        return <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-700"><TriangleAlert size={11} /> Partial</span>
      }
      return <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700"><Check size={11} /> Done</span>
    case 'failed':
      return <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-[10px] font-semibold text-rose-700"><TriangleAlert size={11} /> Failed</span>
  }
}

function ParserCard({
  info, entry, badges, pages, pageable, page, onPageChange, onOpenRun,
}: {
  info: ParserInfo
  entry: CompareEntry
  badges: Badge[]
  pages: PagesResult | null
  pageable: boolean
  page: number
  onPageChange: (page: number) => void
  onOpenRun?: (runId: number) => void
}) {
  const result = entry.result
  // number: saved; null: the save failed; undefined: nothing to say (running, or a live run's rejection).
  const runId = entryRunId(entry)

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
              <p className="text-[10px] text-slate-500">{entry.label ?? (info.execution === 'local' ? 'Runs locally' : 'Cloud API')}</p>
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

        {onOpenRun && typeof runId === 'number' && (
          <button onClick={() => onOpenRun(runId)} className="inline-flex items-center gap-1.5 self-start text-[11px] font-semibold text-indigo-600 hover:text-indigo-800">
            <Check size={12} /> Saved · View run <ExternalLink size={11} />
          </button>
        )}
        {runId === null && (
          <p className="text-[11px] font-medium text-amber-700">Not saved (history store error, see backend log)</p>
        )}

        {entry.status === 'failed' && (
          <p className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs leading-5 text-rose-700">{entry.error}</p>
        )}
        {entry.status === 'queued' && (
          <p className="text-xs text-slate-500">
            {info.execution === 'local' ? 'Waiting for the other local parser: local parsers run one at a time.' : 'Starting…'}
          </p>
        )}
        {entry.status === 'running' && <SlowNote startedAt={entry.startedAt} />}
        {entry.status === 'running' && <div className="h-40 animate-pulse rounded-xl bg-slate-100" />}
        {result && isPartial(result) && (
          <p className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-800">{result.error}</p>
        )}

        {result && pageable && pages && (
          <BoxViewer
            compact
            pages={pages.pages}
            boxes={result.boxes}
            levels={result.box_levels}
            note={result.boxes_note}
            page={page}
            onPageChange={onPageChange}
            runId={typeof runId === 'number' ? runId : null}
            totalPages={pages.page_count}
            downloadName={`${result.filename.replace(/\.[^.]+$/, '')}-${result.parser_id}`}
          />
        )}
        {result && pageable && !pages && <div className="h-40 animate-pulse rounded-xl bg-slate-100" />}
        {result && !pageable && <p className="text-xs text-slate-500">Bounding boxes need a PDF or image.</p>}
      </div>
    </article>
  )
}

/**
 * Side-by-side result cards, shared page navigator, PNG export and the
 * comparison table. Used by live Compare and by saved comparisons; remount
 * with a new `key` to reset the page.
 */
export default function ComparisonResults({ title, entries, pages, pagesError, pageable, onOpenRun }: ComparisonResultsProps) {
  const [page, setPage] = useState(1)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState('')

  const badges = computeBadges(entries)
  const finished = entries.filter((e) => e.status === 'done' && e.result)
  const pageCount = pages?.pages.length ?? 0

  async function exportImage() {
    if (!pages) return
    const pageImage = pages.pages.find((p) => p.page === page)
    if (!pageImage) return

    const panels = finished.map((entry) => {
      const info = parserInfo(entry.parserId)
      const result = entry.result!
      const level = defaultLevel(result.box_levels)
      const boxes = result.boxes.filter((b) => b.page === page && b.level === level)
      return {
        title: entry.label ? `${info.name} · ${entry.label}` : info.name,
        subtitle: exportPanelSubtitle(result, boxes.length, level),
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
        `ParseBench · ${title} · page ${page}`,
        `${stem(title)}-comparison-page-${page}.png`,
      )
    } catch (e) {
      setExportError(e instanceof Error ? e.message : 'Export failed.')
    } finally {
      setExporting(false)
    }
  }

  return (
    <section className="mt-6 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-slate-900">Results</h2>
          <p className="mt-1 text-xs text-slate-500">{title}</p>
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
              disabled={exporting || finished.length === 0 || !pages}
              className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-700 disabled:opacity-40"
            >
              <ImageDown size={14} /> {exporting ? 'Exporting…' : 'Export comparison image'}
            </button>
          )}
        </div>
      </div>

      {pages?.note && <p className="text-[11px] font-medium text-amber-700">{pages.note}</p>}
      {pagesError && <p role="alert" className="text-xs text-rose-600">{pagesError}</p>}
      {exportError && <p role="alert" className="text-xs text-rose-600">{exportError}</p>}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {entries.map((entry) => (
          <ParserCard
            key={entryKey(entry)}
            info={parserInfo(entry.parserId)}
            entry={entry}
            badges={badges[entryKey(entry)] ?? []}
            pages={pages}
            pageable={pageable}
            page={page}
            onPageChange={setPage}
            onOpenRun={onOpenRun}
          />
        ))}
      </div>

      {entries.some((e) => e.status === 'done' || e.status === 'failed') && (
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
              {entries.map((entry) => {
                const info = parserInfo(entry.parserId)
                const r = entry.result
                return (
                  <tr key={entryKey(entry)} className="text-slate-700">
                    <td className="px-5 py-3 font-semibold text-slate-900">
                      <span className="inline-flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: info.color }} />{info.name}</span>
                      {entry.label && <span className="ml-2 text-[10px] font-normal text-slate-500">{entry.label}</span>}
                    </td>
                    <td className="px-5 py-3"><StatusChip entry={entry} /></td>
                    <td className="px-5 py-3 tabular-nums">
                      {r ? `${r.latency_seconds.toFixed(2)}s` : '—'}
                      {r?.cold_start && <span className="ml-1 text-[10px] text-amber-700">(first run)</span>}
                    </td>
                    <td className="px-5 py-3 tabular-nums">{r ? boxLevels(r) : '—'}</td>
                    <td className="px-5 py-3 tabular-nums">{r ? r.output_characters.toLocaleString() : '—'}</td>
                    <td className="px-5 py-3 tabular-nums">{r ? (r.table_count ?? 'Not available') : '—'}</td>
                    <td className="px-5 py-3"><BadgeChips badges={badges[entryKey(entry)] ?? []} /></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
