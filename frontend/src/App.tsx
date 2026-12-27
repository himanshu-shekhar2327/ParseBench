
import { useEffect, useState } from 'react'
import {
  Activity, BarChart3, BookOpen, Check, ChevronDown, Clock3,
  Code2, Columns2, Copy, FileText, FolderOpen, Gauge, History, Layers3,
  Menu, Play, Plus, ScanSearch, Settings, ShieldCheck, Table2, TriangleAlert, UploadCloud, X,
} from 'lucide-react'

import BenchmarkCharts from './components/BenchmarkCharts'
import BoxViewer from './components/BoxViewer'
import CompareView from './components/CompareView'
import DocumentsView from './components/DocumentsView'
import FileDrop from './components/FileDrop'
import ParsersView from './components/ParsersView'
import RunsHistoryView from './components/RunsHistoryView'
import {
  API, ApiError, fetchPages, isPageable, parseFile, savedRunIdOf,
  type BenchmarkSummary, type PagesResult, type ParseResult,
} from './lib/api'
import { LEVEL_ORDER, countByLevel, finestCount, finestCountLabel, isPartial } from './lib/boxes'
import { SLOW_PARSE_NOTE, SLOW_PARSE_SECONDS, formatElapsed } from './lib/elapsed'
import { formatBytes } from './lib/format'
import { getSiteConfig, listParsers } from './lib/libraryApi'
import { PARSERS, defaultCompareSelection, isReady, keepReady, readyParser, readyParserIds, type ParserId } from './lib/parsers'
import { demoNotice } from './lib/site'
import { useElapsedSeconds } from './lib/useElapsed'

type OutputFormat = 'json' | 'markdown' | 'text' | 'table'

function getPlainText(markdown: string): string {
  return markdown
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\*\*(.*?)\*\*/g, '$1')
    .replace(/\*(.*?)\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/^\s*[-*]\s+/gm, '• ')
    .trim()
}

function getStructuredOutput(markdown: string, filename: string) {
  const lines = markdown.split('\n').map((line) => line.trim()).filter(Boolean)
  return {
    filename,
    extracted_text: getPlainText(markdown),
    sections: lines
      .filter((line) => /^#{1,6}\s+/.test(line))
      .map((line) => ({ heading: line.replace(/^#{1,6}\s+/, '') })),
    metadata: {
      character_count: markdown.length,
      line_count: markdown.split('\n').length,
    },
  }
}

function getTables(markdown: string): string[][][] {
  const tables: string[][][] = []
  let currentTable: string[][] = []
  for (const line of markdown.split('\n')) {
    const trimmed = line.trim()
    if (trimmed.startsWith('|') && trimmed.endsWith('|')) {
      const cells = trimmed.slice(1, -1).split('|').map((cell) => cell.trim())
      if (cells.every((cell) => /^:?-{3,}:?$/.test(cell))) continue
      currentTable.push(cells)
    } else if (currentTable.length > 0) {
      if (currentTable.length > 1) tables.push(currentTable)
      currentTable = []
    }
  }
  if (currentTable.length > 1) tables.push(currentTable)
  return tables
}

function getOutputForFormat(format: OutputFormat, markdown: string, filename: string): string {
  if (format === 'json') return JSON.stringify(getStructuredOutput(markdown, filename), null, 2)
  if (format === 'text') return getPlainText(markdown)
  if (format === 'table') {
    const tables = getTables(markdown)
    return JSON.stringify({
      tables,
      message: tables.length ? undefined : 'No Markdown-formatted tables were detected in this parser output.',
    }, null, 2)
  }
  return markdown
}


const nav = [
  { name: 'Benchmark', icon: BarChart3 },
  { name: 'Compare', icon: Columns2 },
  { name: 'Runs history', icon: History },
  { name: 'Documents', icon: FolderOpen },
  { name: 'Parsers', icon: Layers3 },
]

function boxSummary(result: ParseResult): string {
  const counts = countByLevel(result.boxes)
  const parts = LEVEL_ORDER.filter((level) => counts[level]).map((level) => `${counts[level]!.toLocaleString()} ${level}`)
  return parts.length ? parts.join(' · ') : result.boxes_note || 'No boxes returned'
}

export default function App() {
  const [benchmarkSummary, setBenchmarkSummary] = useState<BenchmarkSummary | null>(null)
  const [benchmarkLoading, setBenchmarkLoading] = useState(false)
  const [benchmarkError, setBenchmarkError] = useState('')

  useEffect(() => {
    let cancelled = false

    async function loadBenchmarkSummary() {
      setBenchmarkLoading(true)
      setBenchmarkError('')

      try {
        const response = await fetch(`${API}/api/benchmark/summary`)
        if (!response.ok) throw new Error(`HTTP ${response.status}`)
        const data = (await response.json()) as BenchmarkSummary
        if (!cancelled) setBenchmarkSummary(data)
      } catch (err) {
        if (!cancelled) {
          setBenchmarkError(
            err instanceof Error ? err.message : 'Unable to load benchmark metrics.',
          )
        }
      } finally {
        if (!cancelled) setBenchmarkLoading(false)
      }
    }

    void loadBenchmarkSummary()

    return () => {
      cancelled = true
    }
  }, [])

  const [siteNotice, setSiteNotice] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    getSiteConfig()
      .then((config) => {
        if (!cancelled) setSiteNotice(demoNotice(config))
      })
      .catch(() => {}) // no config means no public demo to warn about
    return () => {
      cancelled = true
    }
  }, [])

  const [file, setFile] = useState<File | null>(null)
  const [parser, setParser] = useState('liteparse')
  const [documentType, setDocumentType] = useState('auto')
  const [outputFormat, setOutputFormat] = useState<OutputFormat>('markdown')
  const [result, setResult] = useState<ParseResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [parseStartedAt, setParseStartedAt] = useState<number | null>(null)
  const parseElapsed = useElapsedSeconds(parseStartedAt)
  const [error, setError] = useState('')
  const [activeNav, setActiveNav] = useState('Benchmark')
  // Compare's parser choice lives here so it survives page switches; local parsers only at first.
  const [compareSelection, setCompareSelection] = useState<Set<ParserId>>(defaultCompareSelection)

  // Which parsers this server can run; null (offer them all) until it answers.
  const [readyParsers, setReadyParsers] = useState<Set<ParserId> | null>(null)

  useEffect(() => {
    let cancelled = false
    listParsers()
      .then((statuses) => {
        if (cancelled) return
        const ready = readyParserIds(statuses)
        setReadyParsers(ready)
        setCompareSelection((current) => keepReady(current, ready))
        setParser((current) => readyParser(current, ready))
      })
      .catch(() => {}) // keep offering every parser; a run that can't work says why
    return () => {
      cancelled = true
    }
  }, [])
  const [previewTab, setPreviewTab] = useState('output')
  const [mobileMenu, setMobileMenu] = useState(false)
  const [copied, setCopied] = useState(false)
  // Page images are rendered once per selected file and reused for every parser.
  const [pages, setPages] = useState<{ file: File; result: PagesResult } | null>(null)
  const [pagesLoading, setPagesLoading] = useState(false)
  const [pagesError, setPagesError] = useState('')
  // A failed Benchmark parse's saved run: its id, null when saving it failed,
  // undefined when no run was due (see savedRunIdOf).
  const [errorRunId, setErrorRunId] = useState<number | null | undefined>(undefined)
  const [openRunId, setOpenRunId] = useState<number | null>(null)

  function selectFile(next: File | undefined) {
    if (!next) return
    setFile(next)
    setResult(null)
    setError('')
    setErrorRunId(undefined)
    setPages(null)
    setPagesError('')
  }

  function clearFile() {
    setFile(null)
    setResult(null)
    setError('')
    setErrorRunId(undefined)
    setPages(null)
    setPagesError('')
  }

  function openRun(id: number) {
    setOpenRunId(id)
    setActiveNav('Runs history')
  }

  /** Load a document (and optionally a parser) on the Benchmark page. Nothing runs until Run is clicked. */
  function openInBenchmark(next: File, parserId?: string) {
    selectFile(next)
    if (parserId && PARSERS.some((p) => p.id === parserId)) setParser(readyParser(parserId, readyParsers))
    setOpenRunId(null)
    setActiveNav('Benchmark')
  }

  function openInCompare(next: File) {
    selectFile(next)
    setOpenRunId(null)
    setActiveNav('Compare')
  }

  async function loadPages(target: File) {
    if (!isPageable(target.name) || pages?.file === target) return
    setPagesLoading(true)
    setPagesError('')
    try {
      const rendered = await fetchPages(target)
      setPages({ file: target, result: rendered })
    } catch (e) {
      setPagesError(e instanceof Error ? e.message : 'Could not render the document pages.')
    } finally {
      setPagesLoading(false)
    }
  }

  async function runParser() {
    if (!file) {
      setError('Choose a document before running the parser.')
      return
    }

    setLoading(true)
    setParseStartedAt(Date.now())
    setError('')
    setErrorRunId(undefined)
    setResult(null)

    try {
      setResult(await parseFile(parser, file))
      void loadPages(file)
    } catch (e) {
      if (e instanceof ApiError) {
        // The backend answered, so it is running; a saved failed run can be opened.
        setError(e.message)
        setErrorRunId(savedRunIdOf(e))
      } else {
        setError(
          e instanceof Error
            ? `${e.message}. Ensure the FastAPI backend is running on port 8000.`
            : 'Unable to reach the parser API.',
        )
      }
    } finally {
      setLoading(false)
      setParseStartedAt(null)
    }
  }

  async function copyOutput() {
  if (!result) return

  const content = getOutputForFormat(
    outputFormat,
    result.output_markdown,
    result.filename,
  )

  try {
    await navigator.clipboard.writeText(content)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1600)
  } catch {
    setError('Clipboard access failed. Select and copy the output manually.')
  }
}

  const selectedParser = PARSERS.find((p) => p.id === parser)!

  return (
    <div className="min-h-screen bg-[#f5f7fb] text-slate-900">
      {mobileMenu && (
        <button
          aria-label="Close menu"
          className="fixed inset-0 z-30 bg-slate-950/40 lg:hidden"
          onClick={() => setMobileMenu(false)}
        />
      )}

      <aside className={`fixed inset-y-0 left-0 z-40 flex w-[248px] flex-col bg-[#111827] text-slate-300 transition-transform lg:translate-x-0 ${mobileMenu ? 'translate-x-0' : '-translate-x-full'}`}>
        <div className="flex h-[76px] items-center gap-3 border-b border-white/[0.08] px-6">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-500 text-white">
            <Activity size={21} />
          </div>
          <div>
            <div className="text-[17px] font-bold tracking-tight text-white">parsebench</div>
            <div className="text-[10px] tracking-[0.18em] text-slate-500">DOCUMENT INTELLIGENCE</div>
          </div>
        </div>

        <button className="mx-4 mt-5 flex items-center justify-between rounded-xl border border-white/10 bg-white/[0.04] px-3 py-3 text-left">
          <span className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-400/15 text-indigo-300">
              <Layers3 size={17} />
            </div>
            <span>
              <span className="block text-xs font-semibold text-white">Parser workspace</span>
              <span className="mt-1 block text-[10px] text-slate-500">Personal workspace</span>
            </span>
          </span>
          <ChevronDown size={15} />
        </button>

        <div className="px-6 pb-2 pt-8 text-[10px] font-bold uppercase tracking-[0.17em] text-slate-500">
          WORKSPACE
        </div>
        <nav className="space-y-1 px-3">
          {nav.map(({ name, icon: Icon }) => (
            <button
              key={name}
              onClick={() => {
                if (name === 'Runs history') setOpenRunId(null)
                setActiveNav(name)
                setMobileMenu(false)
              }}
              className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-[13px] transition ${activeNav === name ? 'bg-indigo-500/15 font-semibold text-indigo-300' : 'text-slate-400 hover:bg-white/5 hover:text-white'}`}
            >
              <Icon size={17} /> {name}
            </button>
          ))}
        </nav>

        <div className="px-6 pb-2 pt-8 text-[10px] font-bold uppercase tracking-[0.17em] text-slate-500">DEVELOPERS</div>
        <nav className="space-y-1 px-3">
          <button onClick={() => setActiveNav('Settings')} className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-[13px] ${activeNav === 'Settings' ? 'bg-indigo-500/15 text-indigo-300' : 'text-slate-400 hover:bg-white/5 hover:text-white'}`}>
            <Settings size={17} /> Settings
          </button>
          <button onClick={() => setActiveNav('API reference')} className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-[13px] ${activeNav === 'API reference' ? 'bg-indigo-500/15 text-indigo-300' : 'text-slate-400 hover:bg-white/5 hover:text-white'}`}>
            <Code2 size={17} /> API reference
          </button>
        </nav>

        <div className="mt-auto border-t border-white/[0.08] p-4">
          <div className="flex items-center gap-3 rounded-xl p-2">
            <div className="flex h-9 w-9 items-center justify-center rounded-full bg-gradient-to-br from-indigo-400 to-violet-600 text-xs font-bold text-white">PB</div>
            <div className="min-w-0 flex-1">
              <div className="text-xs font-semibold text-white">Parser Lab</div>
              <div className="mt-0.5 truncate text-[10px] text-slate-500">Local development</div>
            </div>
            <Settings size={15} className="text-slate-500" />
          </div>
        </div>
      </aside>

      <main className="min-h-screen lg:ml-[248px]">
        <header className="sticky top-0 z-20 flex h-[66px] items-center justify-between border-b border-slate-200/80 bg-white/90 px-4 backdrop-blur-md sm:px-8">
          <div className="flex items-center gap-3">
            <button aria-label="Open navigation" onClick={() => setMobileMenu(true)} className="rounded-lg p-2 hover:bg-slate-100 lg:hidden">
              <Menu size={19} />
            </button>
            <div className="text-xs text-slate-400">Workspace <span className="mx-2">/</span> <span className="font-semibold text-slate-700">{activeNav}</span></div>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-[11px] font-medium text-emerald-700 sm:flex">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" /> {siteNotice ? 'Public demo' : 'Local API'}
            </span>
            <button onClick={() => window.open(`${API}/docs`, '_blank')} className="hidden items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50 sm:flex">
              <BookOpen size={15} /> API docs
            </button>
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-indigo-100 text-[11px] font-bold text-indigo-700">PB</div>
          </div>
        </header>

        {siteNotice && (
          <div role="note" className="flex items-start gap-2 border-b border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800 sm:px-8">
            <TriangleAlert size={15} className="mt-px shrink-0" /> {siteNotice}
          </div>
        )}

        <div className="mx-auto max-w-[1440px] px-4 py-7 sm:px-8 sm:py-9">
          {/* Always mounted, only hidden: leaving Compare mid-run keeps its
              results and lets the run finish instead of losing paid results. */}
          <div hidden={activeNav !== 'Compare'}>
            <CompareView
              file={file}
              onSelectFile={selectFile}
              onClearFile={clearFile}
              selected={compareSelection}
              onSelectedChange={setCompareSelection}
              ready={readyParsers}
              onOpenRun={openRun}
            />
          </div>

          {activeNav === 'Benchmark' ? (
            <>
              <div className="mb-8 flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
                <div>
                  <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-indigo-100 bg-indigo-50 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-indigo-700">
                    <Activity size={12} /> Document intelligence platform
                  </div>
                  <h1 className="text-3xl font-bold tracking-tight text-slate-950 sm:text-[34px]">Parser benchmark</h1>
                  <p className="mt-2 max-w-xl text-sm leading-6 text-slate-500">Evaluate document parsers side by side. Upload a file, choose a parser, and inspect its extracted content and real processing metrics.</p>
                </div>
                <button onClick={runParser} disabled={loading || !file} className="inline-flex items-center justify-center gap-2 self-start rounded-xl bg-indigo-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/20 transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50 sm:self-auto">
                  {loading ? <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" /> : <Play size={15} fill="currentColor" />}
                  {loading ? `Parsing… ${formatElapsed(parseElapsed)}` : 'Run parser'}
                </button>
              </div>

              {loading && parseElapsed >= SLOW_PARSE_SECONDS && (
                <p role="status" className="mb-6 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-800">
                  <Clock3 size={16} className="mt-1 shrink-0" /> {SLOW_PARSE_NOTE}
                </p>
              )}

              <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-base font-bold text-slate-900">Historical benchmark comparison</h2>
                <p className="mt-1 text-xs text-slate-500">Saved results from your benchmark CSVs.</p>

                {benchmarkError && (
                  <p role="alert" className="mt-3 text-xs text-rose-600">{benchmarkError}</p>
                )}

                {benchmarkLoading && !benchmarkSummary && (
                  <p className="mt-3 text-xs text-slate-500">Loading benchmark metrics…</p>
                )}

                {benchmarkSummary && <BenchmarkCharts metrics={benchmarkSummary.metrics} />}

                {benchmarkSummary && (
                  <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                    {benchmarkSummary.metrics.map((metric) => (
                      <article key={metric.parser_id} className="rounded-xl border border-slate-200 p-4">
                        <h3 className="text-sm font-bold text-slate-900">{metric.parser_name}</h3>
                        <p className="mt-3 text-2xl font-bold text-slate-900">
                          {metric.median_latency_seconds == null ? 'N/A' : `${metric.median_latency_seconds.toFixed(2)}s`}
                        </p>
                        <p className="text-xs text-slate-500">Median latency</p>
                        <div className="mt-4 space-y-2 text-xs">
                          <p className="flex justify-between gap-2"><span>P95 latency</span><strong>{metric.p95_latency_seconds == null ? 'N/A' : `${metric.p95_latency_seconds.toFixed(2)}s`}</strong></p>
                          <p className="flex justify-between gap-2"><span>Successful runs</span><strong>{metric.successful_runs}/{metric.sample_size}</strong></p>
                          <p className="flex justify-between gap-2"><span>Unavailable rate</span><strong>{metric.failure_rate_percent == null ? 'N/A' : `${metric.failure_rate_percent.toFixed(2)}%`}</strong></p>
                          <p className="flex justify-between gap-2">
                            <span>Field recovery</span>
                            <strong>
                              {metric.field_accuracy_percent == null
                                ? 'Not measured'
                                : `${metric.field_accuracy_percent.toFixed(1)}% (${metric.field_correct}/${metric.field_total})`}
                            </strong>
                          </p>
                          <p className="flex justify-between gap-2">
                            <span>Table preservation</span>
                            <strong>
                              {metric.structure_accuracy_percent == null
                                ? 'Not measured'
                                : `${metric.structure_accuracy_percent.toFixed(1)}% (${metric.structure_correct}/${metric.structure_total})`}
                            </strong>
                          </p>
                          <p className="flex justify-between gap-2">
                            <span>Cost / overall accuracy</span>
                            <strong>Not measured</strong>
                          </p>
                        </div>
                        <p className="mt-3 text-[10px] text-slate-400">{metric.execution} · {metric.sample_size} runs</p>
                      </article>
                    ))}
                  </div>
                )}

                <button
                  onClick={async () => {
                    setBenchmarkLoading(true)
                    setBenchmarkError('')
                    try {
                      const response = await fetch(`${API}/api/benchmark/summary`)
                      if (!response.ok) throw new Error(`HTTP ${response.status}`)
                      setBenchmarkSummary(await response.json() as BenchmarkSummary)
                    } catch (err) {
                      setBenchmarkError(err instanceof Error ? err.message : 'Unable to load benchmark metrics.')
                    } finally {
                      setBenchmarkLoading(false)
                    }
                  }}
                  disabled={benchmarkLoading}
                  className="mt-4 rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 disabled:opacity-50"
                >
                  {benchmarkLoading ? 'Loading…' : 'Refresh metrics'}
                </button>
              </section>

              <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_0.92fr]">
                <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm sm:p-6">
                  <div className="mb-5 flex items-start justify-between">
                    <div className="flex items-center gap-3">
                      <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><UploadCloud size={20} /></div>
                      <div>
                        <h2 className="text-sm font-bold text-slate-900">Add documents</h2>
                        <p className="mt-1 text-xs text-slate-500">Upload a document to get started</p>
                      </div>
                    </div>
                    <span className="rounded-md bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-500">MAX 20 MB</span>
                  </div>

                  <FileDrop file={file} onSelect={selectFile} onClear={clearFile} />

                  <div className="mt-6 border-t border-slate-100 pt-5">
                    <div className="mb-3 text-xs font-bold text-slate-800">Document type</div>
                    <div className="relative">
                      <select value={documentType} onChange={(e) => setDocumentType(e.target.value)} className="w-full appearance-none rounded-xl border border-slate-200 bg-white px-3 py-3 pr-10 text-xs text-slate-700 outline-none transition focus:border-indigo-400 focus:ring-4 focus:ring-indigo-50">
                        <option value="auto">Auto-detect document type</option>
                        <option value="invoice">Invoice</option>
                        <option value="financial-report">Financial report</option>
                        <option value="contract">Contract</option>
                        <option value="research-paper">Research paper</option>
                        <option value="scanned-document">Scanned document</option>
                      </select>
                      <ChevronDown size={15} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-slate-400" />
                    </div>
                    <p className="mt-2 text-[10px] text-slate-400">Classification is a UI setting; it is not yet sent to the parser API.</p>
                  </div>
                </section>

                <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm sm:p-6">
                  <div className="mb-5 flex items-center gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-50 text-violet-600"><Layers3 size={20} /></div>
                    <div>
                      <h2 className="text-sm font-bold text-slate-900">Configure parser</h2>
                      <p className="mt-1 text-xs text-slate-500">Select the engine for this run</p>
                    </div>
                  </div>

                  <div className="space-y-2.5">
                    {PARSERS.map((p) => (
                      <button key={p.id} disabled={!isReady(p.id, readyParsers)} onClick={() => { setParser(p.id); setResult(null); setError('') }} className={`flex w-full items-center gap-3 rounded-xl border p-3.5 text-left transition disabled:cursor-not-allowed disabled:opacity-50 ${parser === p.id ? 'border-indigo-300 bg-indigo-50/70 ring-1 ring-indigo-100' : 'border-slate-200 enabled:hover:border-slate-300 enabled:hover:bg-slate-50'}`}>
                        <div className="flex h-9 w-9 items-center justify-center rounded-lg" style={{ backgroundColor: `${p.color}18`, color: p.color }}><Layers3 size={18} /></div>
                        <div className="min-w-0 flex-1">
                          <div className="text-xs font-bold text-slate-800">{p.name}</div>
                          <div className="mt-1 text-[10px] text-slate-500">{isReady(p.id, readyParsers) ? p.detail : 'Not available on this server'}</div>
                        </div>
                        <div className={`flex h-5 w-5 items-center justify-center rounded-full border ${parser === p.id ? 'border-indigo-600 bg-indigo-600 text-white' : 'border-slate-300 text-transparent'}`}><Check size={12} /></div>
                      </button>
                    ))}
                  </div>

                  <div className="mt-5 border-t border-slate-100 pt-5">
                    <div className="mb-3 text-xs font-bold text-slate-800">Output format</div>
                    <div className="grid grid-cols-2 gap-2">
                      {[
                        { value: 'json', label: 'Structured JSON' },
                        { value: 'markdown', label: 'Markdown' },
                        { value: 'text', label: 'Plain text' },
                        { value: 'table', label: 'Table extraction' },
                      ].map((fmt) => (
                        <button
                          key={fmt.value}
                          onClick={() => setOutputFormat(fmt.value as OutputFormat)}
                          className={`rounded-lg border px-3 py-2.5 text-xs font-semibold transition ${
                            outputFormat === fmt.value
                              ? 'border-indigo-300 bg-indigo-50 text-indigo-700'
                              : 'border-slate-200 text-slate-500 hover:bg-slate-50'
                          }`}
                        >
                          {fmt.label}
                        </button>
                      ))}
                    </div>
                    <div className="mt-4 flex items-center gap-3 rounded-xl bg-slate-50 p-3">
                      <ShieldCheck size={18} className="text-slate-500" />
                      <div className="flex-1">
                        <div className="text-xs font-semibold text-slate-700">Local processing</div>
                        <div className="mt-1 text-[10px] text-slate-500">Parser-specific execution and metrics</div>
                      </div>
                      <span className="h-2 w-2 rounded-full bg-emerald-500" />
                    </div>
                    <p className="mt-3 text-[10px] leading-5 text-slate-400">Some parsers use cloud APIs. Your selected engine may send the document to its provider.</p>
                  </div>
                </section>
              </div>

              {error && (
                <div role="alert" className="mt-5 flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
                  <X size={18} className="mt-0.5 shrink-0" />
                  <div className="flex-1">
                    {error}
                    {typeof errorRunId === 'number' && (
                      <button onClick={() => openRun(errorRunId)} className="mt-1.5 block text-xs font-semibold text-red-800 underline underline-offset-2">Saved to history · View</button>
                    )}
                    {errorRunId === null && (
                      <span className="mt-1.5 block text-xs font-medium text-amber-800">Not saved (history store error, see backend log)</span>
                    )}
                  </div>
                  <button aria-label="Dismiss error" onClick={() => { setError(''); setErrorRunId(undefined) }}><X size={15} /></button>
                </div>
              )}

              {result ? (
                <>
                  <section className="mt-6 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm sm:p-6">
                    <div className="mb-5 flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                      <div>
                        <div className="flex items-center gap-2">
                          <h2 className="text-sm font-bold text-slate-900">Parsed output</h2>
                          {isPartial(result) ? (
                            <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-1 text-[10px] font-semibold text-amber-700"><TriangleAlert size={11} /> Partial</span>
                          ) : (
                            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-1 text-[10px] font-semibold text-emerald-700"><Check size={11} /> Completed</span>
                          )}
                        </div>
                        <p className="mt-1.5 text-xs text-slate-500">{result.filename} · {result.parser_name}</p>
                      </div>
                      <div className="flex gap-2">
                        <button onClick={copyOutput} className="inline-flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50">{copied ? <Check size={14} /> : <Copy size={14} />}{copied ? 'Copied' : 'Copy output'}</button>
                        <button
                          onClick={() => {
                            const content = getOutputForFormat(outputFormat, result.output_markdown, result.filename)
                            const extensions: Record<OutputFormat, string> = {
                              json: 'json', markdown: 'md', text: 'txt', table: 'json',
                            }
                            const mimeTypes: Record<OutputFormat, string> = {
                              json: 'application/json',
                              markdown: 'text/markdown;charset=utf-8',
                              text: 'text/plain;charset=utf-8',
                              table: 'application/json',
                            }
                            const blob = new Blob([content], { type: mimeTypes[outputFormat] })
                            const url = URL.createObjectURL(blob)
                            const a = document.createElement('a')
                            a.href = url
                            a.download = `${result.filename}.${extensions[outputFormat]}`
                            a.click()
                            URL.revokeObjectURL(url)
                          }}
                          className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-700"
                        >
                          <Plus size={14} /> Export {outputFormat === 'json' || outputFormat === 'table' ? '.json' : outputFormat === 'text' ? '.txt' : '.md'}
                        </button>
                      </div>
                    </div>

                    {isPartial(result) && (
                      <p role="status" className="mb-4 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-800">{result.error}</p>
                    )}

                    <div className="mb-4 flex gap-5 border-b border-slate-200">
                      <button onClick={() => setPreviewTab('output')} className={`border-b-2 pb-3 text-xs font-semibold ${previewTab === 'output' ? 'border-indigo-600 text-indigo-700' : 'border-transparent text-slate-400'}`}>Parsed output</button>
                      <button onClick={() => setPreviewTab('preview')} className={`inline-flex items-center gap-1.5 border-b-2 pb-3 text-xs font-semibold ${previewTab === 'preview' ? 'border-indigo-600 text-indigo-700' : 'border-transparent text-slate-400'}`}>
                        <ScanSearch size={14} /> Bounding boxes
                        {finestCount(result).count > 0 && (
                          <span title={finestCountLabel(result)} className="rounded-full bg-indigo-100 px-1.5 py-0.5 text-[10px] font-bold text-indigo-700">{finestCount(result).count.toLocaleString()}</span>
                        )}
                      </button>
                    </div>

                    {previewTab === 'output' ? (
                      <pre className="max-h-[430px] min-h-[200px] overflow-auto whitespace-pre-wrap rounded-xl bg-[#111827] p-5 font-mono text-xs leading-6 text-slate-200">{getOutputForFormat(outputFormat, result.output_markdown, result.filename)}</pre>
                    ) : !isPageable(result.filename) ? (
                      <div className="flex min-h-[200px] flex-col items-center justify-center rounded-xl border border-slate-200 bg-slate-50 p-8 text-center">
                        <FileText size={35} className="text-indigo-400" />
                        <p className="mt-3 text-sm font-semibold text-slate-800">{result.filename}</p>
                        <p className="mt-2 text-xs text-slate-500">Bounding boxes need a PDF or image.</p>
                      </div>
                    ) : pages && pages.file === file ? (
                      <div className="space-y-2">
                        {pages.result.note && <p className="text-[11px] font-medium text-amber-700">{pages.result.note}</p>}
                        <BoxViewer
                          key={`${result.parser_id}:${result.filename}`}
                          pages={pages.result.pages}
                          boxes={result.boxes}
                          levels={result.box_levels}
                          note={result.boxes_note}
                          downloadName={`${result.filename.replace(/\.[^.]+$/, '')}-${result.parser_id}`}
                          runId={typeof result.run_id === 'number' ? result.run_id : null}
                          totalPages={pages.result.page_count}
                        />
                      </div>
                    ) : (
                      <div className="flex min-h-[200px] flex-col items-center justify-center gap-3 rounded-xl border border-slate-200 bg-slate-50 p-8 text-center">
                        {pagesError ? (
                          <>
                            <p className="text-xs font-medium text-rose-600">{pagesError}</p>
                            <button onClick={() => file && void loadPages(file)} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700">Try again</button>
                          </>
                        ) : (
                          <>
                            <span className={`h-6 w-6 rounded-full border-2 border-indigo-200 border-t-indigo-600 ${pagesLoading ? 'animate-spin' : ''}`} />
                            <p className="text-xs text-slate-500">Rendering pages…</p>
                          </>
                        )}
                      </div>
                    )}
                  </section>

                  <section className="mt-6">
                    <div className="mb-4">
                      <h2 className="text-base font-bold text-slate-900">Performance metrics</h2>
                      <p className="mt-1 text-xs text-slate-500">Measured from the completed API run. Accuracy and confidence require a separate ground-truth evaluation.</p>
                    </div>
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
                      {[
                        { label: 'Processing time', value: `${result.latency_seconds.toFixed(2)}s`, note: result.cold_start ? 'Includes model loading (first run)' : 'End-to-end API timing', icon: Clock3, color: 'text-indigo-600', bg: 'bg-indigo-50' },
                        { label: 'Boxes found', value: finestCountLabel(result), note: boxSummary(result), icon: ScanSearch, color: 'text-sky-600', bg: 'bg-sky-50' },
                        { label: 'Tables detected', value: result.table_count == null ? 'Not available' : String(result.table_count), note: 'From the parser\'s structured output', icon: Table2, color: 'text-teal-600', bg: 'bg-teal-50' },
                        { label: 'Output size', value: formatBytes(result.output_bytes), note: `${result.output_characters.toLocaleString()} characters`, icon: FileText, color: 'text-emerald-600', bg: 'bg-emerald-50' },
                        { label: 'Input size', value: formatBytes(result.input_bytes), note: result.format.toUpperCase() + ' document', icon: Gauge, color: 'text-amber-600', bg: 'bg-amber-50' },
                        { label: 'Parser status', value: result.status === 'success' ? 'Success' : isPartial(result) ? 'Partial' : result.status, note: result.parser_name, icon: ShieldCheck, color: 'text-violet-600', bg: 'bg-violet-50' },
                      ].map((metric) => (
                        <div key={metric.label} className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-medium text-slate-500">{metric.label}</span>
                            <span className={`flex h-9 w-9 items-center justify-center rounded-xl ${metric.bg} ${metric.color}`}><metric.icon size={18} /></span>
                          </div>
                          <div className="mt-4 text-2xl font-bold tracking-tight text-slate-900">{metric.value}</div>
                          <div className="mt-2 text-[10px] text-slate-400">{metric.note}</div>
                        </div>
                      ))}
                    </div>
                    {typeof result.run_id === 'number' ? (
                      <p className="mt-3 flex items-center gap-1.5 text-[11px] text-slate-500">
                        <History size={13} className="text-indigo-500" /> Saved to history ·
                        <button onClick={() => openRun(result.run_id as number)} className="font-semibold text-indigo-600 hover:text-indigo-800">View</button>
                      </p>
                    ) : result.run_id === null ? (
                      <p className="mt-3 text-[11px] text-amber-700">Not saved (history store error, see backend log)</p>
                    ) : null}

                    <div className="mt-5 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm sm:p-6">
                      <div className="flex items-center gap-3">
                        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><BarChart3 size={20} /></div>
                        <div>
                          <h3 className="text-sm font-bold text-slate-900">Run summary</h3>
                          <p className="mt-1 text-xs text-slate-500">Actual measurements from this parser execution</p>
                        </div>
                      </div>
                      <div className="mt-5 grid grid-cols-1 gap-4 border-t border-slate-100 pt-5 sm:grid-cols-3">
                        <div><div className="text-[10px] uppercase tracking-wider text-slate-400">Selected parser</div><div className="mt-2 text-sm font-semibold text-slate-800">{selectedParser.name}</div></div>
                        <div><div className="text-[10px] uppercase tracking-wider text-slate-400">Document</div><div className="mt-2 break-all text-sm font-semibold text-slate-800">{result.filename}</div></div>
                        <div><div className="text-[10px] uppercase tracking-wider text-slate-400">Document type setting</div><div className="mt-2 text-sm font-semibold capitalize text-slate-800">{documentType.replaceAll('-', ' ')}</div></div>
                      </div>
                    </div>
                  </section>
                </>
              ) : (
                <section className="mt-6 rounded-2xl border border-dashed border-slate-300 bg-white/70 px-5 py-9 text-center">
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-500"><Activity size={22} /></div>
                  <h2 className="mt-4 text-sm font-bold text-slate-800">Your results will appear here</h2>
                  <p className="mx-auto mt-2 max-w-md text-xs leading-5 text-slate-500">Upload a document, choose one of the available parsers, and click Run parser. Results will include extracted content and measured performance metrics.</p>
                </section>
              )}
            </>
          ) : activeNav === 'Compare' ? null : activeNav === 'Runs history' ? (
            <RunsHistoryView
              openRunId={openRunId}
              onOpenRunChange={setOpenRunId}
              onRunAgain={openInBenchmark}
              onOpenInCompare={openInCompare}
              onGoToBenchmark={() => setActiveNav('Benchmark')}
            />
          ) : activeNav === 'Documents' ? (
            <DocumentsView onRun={(next) => openInBenchmark(next)} onCompare={openInCompare} onOpenRun={openRun} />
          ) : activeNav === 'Parsers' ? (
            <ParsersView
              benchmark={benchmarkSummary}
              onTry={(parserId) => {
                setParser(readyParser(parserId, readyParsers))
                setResult(null)
                setError('')
                setErrorRunId(undefined)
                setActiveNav('Benchmark')
              }}
            />
          ) : (
            <section className="rounded-2xl border border-slate-200 bg-white p-8 shadow-sm sm:p-12">
              <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><Layers3 size={23} /></div>
              <h1 className="mt-5 text-2xl font-bold text-slate-900">{activeNav}</h1>
              <p className="mt-2 max-w-lg text-sm leading-6 text-slate-500">
                {activeNav === 'API reference' ? 'Explore the FastAPI endpoints and test parser requests in the interactive API documentation.' :
                 'Workspace settings will be added in a future iteration.'}
              </p>
              {activeNav === 'API reference' ? (
                <button onClick={() => window.open(`${API}/docs`, '_blank')} className="mt-5 inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700"><Code2 size={15} /> Open API documentation</button>
              ) : (
                <button onClick={() => setActiveNav('Benchmark')} className="mt-5 rounded-lg bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700">Back to benchmark</button>
              )}
            </section>
          )}

          <footer className="mt-10 flex flex-col justify-between gap-2 border-t border-slate-200 py-5 text-[10px] text-slate-400 sm:flex-row">
            <span>Parsebench · Document parser evaluation workspace</span>
            <span>Metrics are measured per run · Accuracy requires ground-truth validation</span>
          </footer>
        </div>
      </main>
    </div>
  )
}
