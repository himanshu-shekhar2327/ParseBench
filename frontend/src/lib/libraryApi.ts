// Calls for saved runs, documents, samples and parser status.
import type { AgreementResult } from './agreement.ts'
import { API, readJson, type PagesResult } from './api.ts'
import type { Recommendation } from './recommend.ts'
import type { SiteConfig } from './site.ts'
import {
  annotatedQuery,
  runsQueryString,
  type AnnotatedOptions,
  type DocumentDetail,
  type DocumentSummary,
  type ParserStatus,
  type RunQuery,
  type RunSummary,
  type SampleDocument,
  type SavedRun,
} from './library.ts'

async function getJson<T>(path: string): Promise<T> {
  return readJson<T>(await fetch(`${API}${path}`))
}

async function remove(path: string): Promise<void> {
  await readJson<void>(await fetch(`${API}${path}`, { method: 'DELETE' }))
}

async function fileFrom(path: string, filename: string): Promise<File> {
  const response = await fetch(`${API}${path}`)
  if (!response.ok) await readJson(response) // throws ApiError with the backend's detail
  return new File([await response.blob()], filename, { type: response.headers.get('content-type') ?? '' })
}

function withQuery(path: string, query: string): string {
  return query ? `${path}?${query}` : path
}

export function getSiteConfig(): Promise<SiteConfig> {
  return getJson('/api/config')
}

export function listRuns(query: RunQuery): Promise<{ runs: RunSummary[]; total: number }> {
  return getJson(withQuery('/api/runs', runsQueryString(query)))
}

export function getRun(id: number): Promise<SavedRun> {
  return getJson(`/api/runs/${id}`)
}

export function deleteRun(id: number): Promise<void> {
  return remove(`/api/runs/${id}`)
}

export function runsCsvUrl(query: RunQuery): string {
  // The export covers every matching run, so paging is dropped.
  const filters = runsQueryString({ ...query, limit: undefined, offset: undefined })
  return `${API}${withQuery('/api/runs/export.csv', filters)}`
}

export function listDocuments(q?: string, format?: string): Promise<{ documents: DocumentSummary[]; total_bytes: number }> {
  const params = new URLSearchParams()
  if (q) params.append('q', q)
  if (format) params.append('format', format)
  return getJson(withQuery('/api/documents', params.toString()))
}

export function getDocument(id: string): Promise<DocumentDetail> {
  return getJson(`/api/documents/${id}`)
}

export function deleteDocument(id: string): Promise<void> {
  return remove(`/api/documents/${id}`)
}

export function documentPages(id: string): Promise<PagesResult> {
  return getJson(`/api/documents/${id}/pages`)
}

export function documentFileUrl(id: string): string {
  return `${API}/api/documents/${id}/file`
}

export function thumbnailUrl(id: string): string {
  return `${API}/api/documents/${id}/thumbnail`
}

export function documentFile(id: string, filename: string): Promise<File> {
  return fileFrom(`/api/documents/${id}/file`, filename)
}

export async function listSamples(): Promise<SampleDocument[]> {
  return (await getJson<{ samples: SampleDocument[] }>('/api/samples')).samples
}

export function sampleFile(sample: SampleDocument): Promise<File> {
  return fileFrom(`/api/samples/file?${new URLSearchParams({ path: sample.path })}`, sample.filename)
}

export async function listParsers(): Promise<ParserStatus[]> {
  return (await getJson<{ parsers: ParserStatus[] }>('/api/parsers')).parsers
}

export function annotatedUrl(runId: number, opts: AnnotatedOptions): string {
  return `${API}/api/runs/${runId}/annotated?${annotatedQuery(opts)}`
}

/** The annotated ZIP or PDF as a file; throws ApiError with the backend's message on failure. */
export function annotatedFile(runId: number, opts: AnnotatedOptions, filename: string): Promise<File> {
  return fileFrom(`/api/runs/${runId}/annotated?${annotatedQuery(opts)}`, filename)
}

/** Where 2-4 saved runs of one document read the same text. */
export function getAgreement(runIds: readonly number[]): Promise<AgreementResult> {
  return getJson(`/api/agreement?runs=${runIds.join(',')}`)
}

export function getRecommendation(documentId: string): Promise<Recommendation> {
  return getJson(`/api/documents/${documentId}/recommendation`)
}

export function reportUrl(documentId: string): string {
  return `${API}/api/documents/${documentId}/report.pdf`
}
