// Types and pure helpers for a document's parser recommendation.
// No runtime imports, so `node --test` can load this file directly.
import type { RunStatus } from './library.ts'

export type DocType = {
  type: 'digital' | 'scanned' | 'mixed'
  pages: number | null
  scanned_pages: number
}

export type RecommendationRow = {
  parser_id: string
  parser_name: string
  run_id: number
  status: RunStatus
  latency_seconds: number | null
  cold_start: boolean
  table_count: number | null
  agreement: number | null
  low_confidence: number | null
  cost_per_page: number | null
  cost_document: number | null
  disagree_regions: number | null
  truncated: boolean
}

export type Verdict = {
  /** The recommended parser, or null when ParseBench does not pick one (the headline says why). */
  parser_id: string | null
  headline: string
  reasons: string[]
  alternative: string | null
}

export type Recommendation = {
  document_id: string
  filename: string
  doctype: DocType | null
  rows: RecommendationRow[]
  verdict: Verdict
  caveats: string[]
}

const STATUS_LABELS: Record<RunStatus, string> = {
  success: 'Success',
  partial: 'Partial',
  failed: 'Failed',
  timeout: 'Timed out',
}

/** "Free", "≈$0.0100" or "—"; costs are list-price estimates. */
export function formatCost(perPage: number | null): string {
  if (perPage === null) return '—'
  return perPage === 0 ? 'Free' : `≈$${perPage.toFixed(4)}`
}

/** "Scanned (all 9 pages)", "Mixed: 3 of 9 pages scanned", …; null when there is nothing to say. */
export function docTypeLabel(doctype: DocType | null, extension: string): string | null {
  if (!doctype) return null
  if (extension.toLowerCase() !== '.pdf') return doctype.type === 'scanned' ? 'Image (read with OCR)' : null
  if (doctype.type === 'scanned') return doctype.pages === 1 ? 'Scanned' : `Scanned (all ${doctype.pages} pages)`
  if (doctype.type === 'mixed') return `Mixed: ${doctype.scanned_pages} of ${doctype.pages} pages scanned`
  return 'Digital (text layer on every page)'
}

function extensionOf(filename: string): string {
  const match = filename.match(/\.[^.]+$/)
  return match ? match[0] : ''
}

function rowLine(row: RecommendationRow): string {
  const parts = [STATUS_LABELS[row.status]]
  if (row.status === 'success' || row.status === 'partial') {
    if (row.latency_seconds !== null) parts.push(`${row.latency_seconds.toFixed(1)} s`)
    if (row.cost_per_page !== null) parts.push(`${formatCost(row.cost_per_page)} per page`)
    if (row.agreement !== null) parts.push(`agreement ${Math.round(row.agreement * 100)}%`)
  }
  return `${row.parser_name}: ${parts.join(', ')}`
}

/** Plain text for "Copy summary": the verdict, one line per parser, and the caveats. */
export function summaryText(rec: Recommendation): string {
  const label = docTypeLabel(rec.doctype, extensionOf(rec.filename))
  const lines = [`ParseBench: ${rec.filename}${label ? ` (${label})` : ''}`, '', rec.verdict.headline]
  lines.push(...rec.verdict.reasons.map((reason) => `- ${reason}`))
  if (rec.verdict.alternative) lines.push(rec.verdict.alternative)
  lines.push('', ...rec.rows.map(rowLine), '', ...rec.caveats)
  return lines.join('\n')
}
