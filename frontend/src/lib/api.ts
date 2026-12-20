// Types and calls for the ParseBench FastAPI backend.

/**
 * Where the backend is. VITE_API_URL wins when set; a production build is served by the
 * backend itself, so it uses the same origin; development (and Node tests) use the local backend.
 */
export function apiBase(env?: { DEV?: boolean; VITE_API_URL?: string }): string {
  if (env?.VITE_API_URL) return env.VITE_API_URL.replace(/\/$/, '')
  return env?.DEV === false ? '' : 'http://127.0.0.1:8000'
}

export const API = apiBase(import.meta.env)

export type BoxKind = 'title' | 'text' | 'table' | 'figure' | 'list' | 'header_footer' | 'other'
export type BoxLevel = 'block' | 'line' | 'word'

/** A bounding box in page fractions (0..1), origin top-left. */
export type Box = {
  page: number
  x0: number
  y0: number
  x1: number
  y1: number
  kind: BoxKind
  level: BoxLevel
  text: string
  /** OCR confidence 0..1, when the parser reports one (Azure words, LiteParse OCR lines and words). */
  confidence?: number
}

export type ParseResult = {
  status: string
  parser_id: string
  parser_name: string
  filename: string
  format: string
  input_bytes: number
  latency_seconds: number
  output_bytes: number
  output_characters: number
  output_markdown: string
  error?: string
  boxes: Box[]
  box_levels: BoxLevel[]
  boxes_note: string | null
  table_count: number | null
  cold_start: boolean
  /** Set when the run was saved to history; null when saving failed. */
  run_id?: number | null
  document_id?: string | null
}

export type PageImage = {
  page: number
  width_px: number
  height_px: number
  /** JPEG data URL */
  image: string
}

export type PagesResult = {
  page_count: number
  rendered_pages: number
  pages: PageImage[]
  note: string | null
}

export type BenchmarkMetric = {
  parser_id: string
  parser_name: string
  execution: string
  sample_size: number
  successful_runs: number
  failed_runs: number
  unsupported_runs: number
  failure_rate_percent: number | null
  median_latency_seconds: number | null
  p95_latency_seconds: number | null
  field_accuracy_percent: number | null
  field_correct: number | null
  field_total: number | null
  structure_accuracy_percent: number | null
  structure_correct: number | null
  structure_total: number | null
  cost_per_1000_pages_usd: number | null
  runs_locally: boolean
  notes: string[]
}

export type BenchmarkSummary = {
  source: string
  metrics: BenchmarkMetric[]
  methodology: {
    failure_rate: string
    accuracy: string
    cost: string
  }
}

/** Same list as backend/pages.py PAGEABLE_EXTENSIONS. */
const PAGEABLE_EXTENSIONS = ['.pdf', '.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.webp']

export function isPageable(filename: string): boolean {
  const dot = filename.lastIndexOf('.')
  return dot >= 0 && PAGEABLE_EXTENSIONS.includes(filename.slice(dot).toLowerCase())
}

/** An API error with its HTTP status, and the saved run id for failed parses. */
export class ApiError extends Error {
  status: number
  runId: number | null

  constructor(message: string, status: number, runId: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.runId = runId
  }
}

/**
 * The saved run of a failed parse: its id when it was saved, null when the
 * backend tried to save it and could not (a 502/504 without run_id), and
 * undefined when no run was due (a rejected request or an unreachable API).
 */
export function savedRunIdOf(error: unknown): number | null | undefined {
  if (!(error instanceof ApiError)) return undefined
  if (error.runId !== null) return error.runId
  return error.status === 502 || error.status === 504 ? null : undefined
}

/** Parse a JSON response, or throw ApiError with the backend's `detail`. */
export async function readJson<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T

  let data: unknown = null
  try {
    data = await response.json()
  } catch {
    // Non-JSON error bodies fall through to the generic message below.
  }

  if (!response.ok) {
    const body = data as { detail?: unknown; run_id?: unknown } | null
    const detail = body?.detail
    const runId = typeof body?.run_id === 'number' ? body.run_id : null
    throw new ApiError(typeof detail === 'string' ? detail : `Request failed (HTTP ${response.status})`, response.status, runId)
  }

  return data as T
}

async function postFile<T>(path: string, file: File): Promise<T> {
  const body = new FormData()
  body.append('file', file)
  return readJson<T>(await fetch(`${API}${path}`, { method: 'POST', body }))
}

export function parseFile(parserId: string, file: File): Promise<ParseResult> {
  return postFile<ParseResult>(`/api/parse/${parserId}`, file)
}

export function fetchPages(file: File): Promise<PagesResult> {
  return postFile<PagesResult>('/api/pages', file)
}
