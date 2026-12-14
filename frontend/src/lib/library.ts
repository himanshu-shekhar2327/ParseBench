// Types and pure helpers for saved runs, documents, samples and parsers.
// No network calls here (see libraryApi.ts), so `node --test` can load it.
import { isPageable, type BoxKind, type BoxLevel, type ParseResult } from './api.ts'
import { KIND_ORDER, type CompareEntry } from './boxes.ts'

export type RunStatus = 'success' | 'partial' | 'failed' | 'timeout'

export type RunSummary = {
  id: number
  created_at: string
  document_id: string
  filename: string
  extension: string
  parser_id: string
  parser_name: string
  status: RunStatus
  error: string | null
  latency_seconds: number | null
  cold_start: boolean
  output_characters: number
  table_count: number | null
  box_count: number
  box_level: BoxLevel | null
}

/** A saved run with its output, shaped like a ParseResult. */
export type SavedRun = Omit<ParseResult, 'latency_seconds' | 'status' | 'error'> & RunSummary & { run_id: number }

export type DocumentSummary = {
  id: string
  filename: string
  extension: string
  size_bytes: number
  page_count: number | null
  created_at: string
  last_run_at: string
  run_count: number
  parser_ids: string[]
}

export type DocumentDetail = DocumentSummary & { runs: RunSummary[] }

export type SampleDocument = {
  path: string
  filename: string
  extension: string
  size_bytes: number
  category: string | null
  document_id: string
  in_library: boolean
}

export type ParserStats = {
  runs: number
  successes: number
  failures: number
  median_warm_latency_seconds: number | null
  last_run_at: string | null
}

export type ParserStatus = {
  id: string
  name: string
  type: 'local' | 'cloud'
  supported_formats: string[]
  box_levels: BoxLevel[]
  configured: boolean
  missing_env: string[]
  stats: ParserStats
}

export type RunQuery = {
  q?: string
  parser?: string
  status?: string
  document?: string
  sort?: 'created_at' | 'latency' | 'boxes'
  order?: 'asc' | 'desc'
  limit?: number
  offset?: number
}

const QUERY_KEYS: (keyof RunQuery)[] = ['q', 'parser', 'status', 'document', 'sort', 'order', 'limit', 'offset']

/** Query string for /api/runs (no leading "?"); empty values are left out. */
export function runsQueryString(query: RunQuery): string {
  const params = new URLSearchParams()
  for (const key of QUERY_KEYS) {
    const value = query[key]
    if (value !== undefined && value !== null && value !== '') params.append(key, String(value))
  }
  return params.toString()
}

/** Why the selected runs can't be compared, or null when they can. */
export function compareSelectionProblem(runs: readonly RunSummary[]): string | null {
  if (runs.length < 2) return 'Select at least 2 runs.'
  if (runs.length > 4) return 'Select at most 4 runs.'
  if (new Set(runs.map((run) => run.document_id)).size > 1) return 'Pick runs of the same document.'
  return null
}

function newer(a: RunSummary, b: RunSummary): boolean {
  return a.created_at > b.created_at || (a.created_at === b.created_at && a.id > b.id)
}

/** For each parser (in the given order): its newest successful run and how many runs it has. */
export function latestRunPerParser(
  runs: readonly RunSummary[],
  parserIds: readonly string[],
): { parserId: string; latest: RunSummary | null; runCount: number }[] {
  return parserIds.map((parserId) => {
    const own = runs.filter((run) => run.parser_id === parserId)
    let latest: RunSummary | null = null
    for (const run of own) {
      if (run.status === 'success' && (latest === null || newer(run, latest))) latest = run
    }
    return { parserId, latest, runCount: own.length }
  })
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

function sameDay(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate()
}

/** "Today 10:42", "Yesterday 18:05", "3 Dec 10:42" or "3 Dec 2025", in local time. */
export function formatRunTime(iso: string, now: Date): string {
  const when = new Date(iso)
  const time = `${String(when.getHours()).padStart(2, '0')}:${String(when.getMinutes()).padStart(2, '0')}`
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1)
  if (sameDay(when, now)) return `Today ${time}`
  if (sameDay(when, yesterday)) return `Yesterday ${time}`
  const day = `${when.getDate()} ${MONTHS[when.getMonth()]}`
  return when.getFullYear() === now.getFullYear() ? `${day} ${time}` : `${day} ${when.getFullYear()}`
}

/** Rows for the format-support matrix: most widely supported formats first. */
export function formatMatrix(
  parsers: readonly Pick<ParserStatus, 'id' | 'supported_formats'>[],
): { format: string; parserIds: string[]; boxes: boolean }[] {
  const formats = new Set(parsers.flatMap((parser) => parser.supported_formats))
  return [...formats]
    .map((format) => ({
      format,
      parserIds: parsers.filter((parser) => parser.supported_formats.includes(format)).map((parser) => parser.id),
      boxes: isPageable(`x${format}`),
    }))
    .sort((a, b) => b.parserIds.length - a.parserIds.length || a.format.localeCompare(b.format))
}

/** A saved run as a comparison card entry, keyed by run so one parser can appear twice. */
export function toCompareEntry(run: SavedRun, label: string): CompareEntry {
  const base = { key: `run-${run.id}`, parserId: run.parser_id, label }
  // A partial run kept its output (with its note in `error`), so it shows as a finished card.
  if (run.status === 'success' || run.status === 'partial') {
    return { ...base, status: 'done', result: run as unknown as ParseResult }
  }
  return { ...base, status: 'failed', error: run.error ?? 'This run failed.', runId: run.id }
}

/** A card's saved run: its id, null when saving failed, undefined when there is nothing to say. */
export function entryRunId(entry: CompareEntry): number | null | undefined {
  if (entry.status === 'done') return entry.result?.run_id
  if (entry.status === 'failed') return entry.runId
  return undefined
}

export type AnnotatedOptions = {
  format: 'zip' | 'pdf'
  style: 'black' | 'kind'
  level: BoxLevel | null
  hidden: readonly BoxKind[]
}

/** Query for /api/runs/{id}/annotated: keys in a fixed order, hidden kinds in KIND_ORDER. */
export function annotatedQuery(opts: AnnotatedOptions): string {
  const parts = [`format=${opts.format}`, `style=${opts.style}`]
  if (opts.level) parts.push(`level=${opts.level}`)
  const hidden = KIND_ORDER.filter((kind) => opts.hidden.includes(kind))
  if (hidden.length) parts.push(`hide=${hidden.join(',')}`)
  return parts.join('&')
}
