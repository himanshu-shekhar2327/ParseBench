import { useEffect, useState } from 'react'
import { Check, Cloud, Cpu, Layers3, Play, X } from 'lucide-react'

import type { BenchmarkSummary } from '../lib/api'
import { formatMatrix, type ParserStatus } from '../lib/library'
import { listParsers } from '../lib/libraryApi'
import { PARSERS } from '../lib/parsers'

type ParsersViewProps = {
  benchmark: BenchmarkSummary | null
  onTry: (parserId: string) => void
}

function parserColor(parserId: string) {
  return PARSERS.find((p) => p.id === parserId)?.color ?? '#94a3b8'
}

function plural(count: number, word: string) {
  return `${count.toLocaleString()} ${word}${count === 1 ? '' : 's'}`
}

function ReadyLine({ parser }: { parser: ParserStatus }) {
  if (parser.configured) {
    return <p className="flex items-center gap-1.5 text-xs font-semibold text-emerald-700"><Check size={14} /> Ready</p>
  }
  return (
    <p className="flex items-start gap-1.5 text-xs font-semibold text-rose-700">
      <X size={14} className="mt-px shrink-0" />
      <span className="break-all">
        {parser.missing_env.length
          ? `Not configured: set ${parser.missing_env.join(', ')}`
          : 'Not installed (Python package missing)'}
      </span>
    </p>
  )
}

/** What each parser can do, whether it is ready, and how it has done on your runs. */
export default function ParsersView({ benchmark, onTry }: ParsersViewProps) {
  const [parsers, setParsers] = useState<ParserStatus[] | null>(null)
  const [error, setError] = useState('')
  const [hoverFormat, setHoverFormat] = useState<string | null>(null)
  const [pinnedFormat, setPinnedFormat] = useState<string | null>(null)
  const [pinnedParser, setPinnedParser] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    let cancelled = false
    listParsers()
      .then((loaded) => { if (!cancelled) { setParsers(loaded); setError('') } })
      .catch((e) => { if (!cancelled) setError(e instanceof Error ? e.message : 'Could not load the parsers.') })
    return () => { cancelled = true }
  }, [reloadToken])

  if (error) {
    return (
      <div role="alert" className="flex items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
        {error}
        <button onClick={() => setReloadToken((n) => n + 1)} className="rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs font-semibold">Try again</button>
      </div>
    )
  }
  if (!parsers) {
    return (
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {[0, 1, 2, 3].map((n) => <div key={n} className="h-56 animate-pulse rounded-2xl bg-slate-100" />)}
      </div>
    )
  }

  const matrix = formatMatrix(parsers)
  const activeFormat = hoverFormat ?? pinnedFormat
  const activeRow = matrix.find((row) => row.format === activeFormat) ?? null

  return (
    <div>
      <div className="mb-6">
        <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-indigo-700">
          <Layers3 size={12} /> Integrations
        </div>
        <h1 className="text-3xl font-bold tracking-tight text-slate-950">Parsers</h1>
        <p className="mt-2 text-sm text-slate-500">Which parsers are ready on this computer, what they accept, and how they have done on your runs.</p>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {parsers.map((parser) => {
          const metric = benchmark?.metrics.find((m) => m.parser_id === parser.id)
          const { stats } = parser
          return (
            <article key={parser.id} className="flex flex-col rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
              <div className="flex items-start justify-between gap-3">
                <h2 className="flex items-center gap-2.5 text-base font-bold text-slate-900">
                  <span className="h-3 w-3 shrink-0 rounded-full" style={{ backgroundColor: parserColor(parser.id) }} />
                  {parser.name}
                </h2>
                <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-[10px] font-semibold ${parser.type === 'local' ? 'bg-emerald-50 text-emerald-700' : 'bg-violet-50 text-violet-700'}`}>
                  {parser.type === 'local' ? <Cpu size={12} /> : <Cloud size={12} />}
                  {parser.type === 'local' ? 'Local · Free' : 'Cloud · Uses credits'}
                </span>
              </div>
              <div className="mt-3"><ReadyLine parser={parser} /></div>
              <dl className="mt-4 space-y-2 text-xs">
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Boxes</dt>
                  <dd className="text-right font-medium text-slate-800">{parser.box_levels.length ? parser.box_levels.map((level) => `${level}s`).join(' · ') : 'None'}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Your runs</dt>
                  <dd className="text-right font-medium text-slate-800">{stats.runs.toLocaleString()} · {stats.successes.toLocaleString()} ok · {stats.failures.toLocaleString()} failed</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Median (warm)</dt>
                  <dd className="text-right font-medium text-slate-800">{stats.median_warm_latency_seconds == null ? 'No warm runs yet' : `${stats.median_warm_latency_seconds.toFixed(2)} s`}</dd>
                </div>
                {metric && metric.median_latency_seconds != null && (
                  <div className="flex justify-between gap-3">
                    <dt className="text-slate-500">Batch benchmark</dt>
                    <dd className="text-right font-medium text-slate-800">median {metric.median_latency_seconds.toFixed(2)} s · {plural(metric.sample_size, 'doc')}</dd>
                  </div>
                )}
              </dl>
              {parser.configured && (
                <button onClick={() => onTry(parser.id)} className="mt-5 inline-flex items-center justify-center gap-2 self-start rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
                  <Play size={12} fill="currentColor" /> Try it on Benchmark
                </button>
              )}
            </article>
          )
        })}
      </div>

      <section className="mt-8 rounded-2xl border border-slate-200/80 bg-white shadow-sm">
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div>
            <h2 className="text-sm font-bold text-slate-900">Format support</h2>
            <p className="mt-1 text-xs text-slate-500">Hover or click a format to see who accepts it. Click a parser to pin its formats.</p>
          </div>
          <p className="text-xs text-slate-500" aria-live="polite">
            {activeRow
              ? `${activeRow.format}: ${activeRow.parserIds.length} of ${parsers.length} parsers · ${activeRow.boxes ? 'Boxes ✓' : 'No boxes'}`
              : pinnedParser
                ? `${parsers.find((p) => p.id === pinnedParser)?.name}: ${plural(parsers.find((p) => p.id === pinnedParser)?.supported_formats.length ?? 0, 'format')}`
                : ' '}
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-xs" onMouseLeave={() => setHoverFormat(null)}>
            <thead className="bg-slate-50 text-[11px] text-slate-500">
              <tr>
                <th className="px-5 py-2.5 text-left font-semibold">Format</th>
                {parsers.map((parser) => (
                  <th key={parser.id} className="px-3 py-2 text-center">
                    <button
                      onClick={() => setPinnedParser(pinnedParser === parser.id ? null : parser.id)}
                      aria-pressed={pinnedParser === parser.id}
                      className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 font-semibold ${pinnedParser === parser.id ? 'bg-indigo-100 text-indigo-800' : 'hover:bg-slate-200/60'}`}
                    >
                      <span className="h-2 w-2 rounded-full" style={{ backgroundColor: parserColor(parser.id) }} />
                      {parser.name}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {matrix.map((row) => {
                const active = row.format === activeFormat
                const dimmed = !!pinnedParser && !row.parserIds.includes(pinnedParser)
                return (
                  <tr
                    key={row.format}
                    onMouseEnter={() => setHoverFormat(row.format)}
                    onClick={() => setPinnedFormat(pinnedFormat === row.format ? null : row.format)}
                    className={`cursor-pointer transition-opacity ${active ? 'bg-indigo-50/60' : ''} ${dimmed ? 'opacity-35' : ''}`}
                  >
                    <td className="whitespace-nowrap px-5 py-2">
                      <span className="font-mono font-semibold text-slate-800">{row.format}</span>
                      <span className={`ml-2 text-[10px] ${row.boxes ? 'text-indigo-600' : 'text-slate-400'}`}>{row.boxes ? 'Boxes ✓' : 'No boxes'}</span>
                    </td>
                    {parsers.map((parser) => {
                      const supported = row.parserIds.includes(parser.id)
                      const lit = supported && (active || pinnedParser === parser.id)
                      return (
                        <td key={parser.id} className="px-3 py-2 text-center">
                          {supported ? (
                            <span
                              aria-label={`${parser.name} accepts ${row.format}`}
                              className="inline-flex h-6 w-6 items-center justify-center rounded-full"
                              style={lit ? { backgroundColor: parserColor(parser.id), color: 'white' } : { color: parserColor(parser.id) }}
                            >
                              <Check size={13} strokeWidth={3} />
                            </span>
                          ) : (
                            <span aria-label={`${parser.name} does not accept ${row.format}`} className="text-slate-300">—</span>
                          )}
                        </td>
                      )
                    })}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
