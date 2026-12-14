// Types and pure helpers for agreement between parsers and low-confidence words.
// Only type imports here, so `node --test` can load this file directly.
import type { Box, BoxLevel } from './api.ts'
import type { CompareEntry } from './boxes.ts'

export type AgreementStatus = 'agree' | 'mixed' | 'disagree' | 'unchecked'

export type AgreementRegion = {
  /** Index into the run's own `boxes` list. */
  box_index: number
  status: AgreementStatus
  numbers_differ: boolean
  /** Each run's text in this place, keyed by run id; only on mixed and disagree regions. */
  readings?: Record<string, string>
}

export type RunAgreement = {
  run_id: number
  parser_id: string
  /** 0..1, or null when the run was not compared. */
  agreement: number | null
  compared_with: number[]
  /** Saved before full block text was kept; run the parser again for a full comparison. */
  truncated: boolean
  not_compared: string | null
  regions: AgreementRegion[]
}

export type AgreementResult = {
  document_id: string
  runs: RunAgreement[]
  note: string
}

/** Same values as backend/annotate.py AGREEMENT_COLORS. */
export const AGREEMENT_COLORS: Record<AgreementStatus, string> = {
  agree: '#10b981',
  mixed: '#f59e0b',
  disagree: '#ef4444',
  unchecked: '#94a3b8',
}

export const AGREEMENT_LABELS: Record<AgreementStatus, string> = {
  agree: 'Same text',
  mixed: 'Partly the same',
  disagree: 'Different',
  unchecked: 'Not checked',
}

export const AGREEMENT_ORDER: AgreementStatus[] = ['agree', 'mixed', 'disagree', 'unchecked']

export const AGREEMENT_NOTE = 'Agreement means the parsers read the same text, not that the text is right.'

/** Boxes whose OCR confidence is below this are "low confidence". */
export const LOW_CONFIDENCE = 0.8

const LEVELS: BoxLevel[] = ['block', 'line', 'word']

export function statusByBox(regions: readonly AgreementRegion[]): Map<number, AgreementRegion> {
  return new Map(regions.map((region) => [region.box_index, region]))
}

export function formatAgreement(value: number | null | undefined): string {
  return value == null ? '—' : `${Math.round(value * 100)}%`
}

/**
 * Low-confidence boxes at the most detailed level that has confidence values,
 * or null when the parser reported none (old runs, native PDF text, Docling, LlamaParse).
 */
export function lowConfidence(boxes: readonly Box[]): { level: BoxLevel; count: number } | null {
  const withConfidence = boxes.filter((box) => box.confidence !== undefined)
  const level = [...LEVELS].reverse().find((l) => withConfidence.some((box) => box.level === l))
  if (!level) return null
  return {
    level,
    count: withConfidence.filter((box) => box.level === level && box.confidence! < LOW_CONFIDENCE).length,
  }
}

/** The saved run ids to check once every card has finished: null while any run is queued or running, or with fewer than 2. */
export function agreementRunIds(entries: readonly CompareEntry[]): number[] | null {
  if (entries.some((entry) => entry.status === 'queued' || entry.status === 'running')) return null
  const ids = entries.flatMap((entry) =>
    entry.status === 'done' && typeof entry.result?.run_id === 'number' ? [entry.result.run_id] : [],
  )
  const unique = [...new Set(ids)]
  return unique.length >= 2 ? unique : null
}

/** A word as the backend's number token ("$4,520.00" → "4520"), or null when it holds no number. */
export function numberToken(word: string): string | null {
  const match = word.normalize('NFKC').match(/\d[\d,]*(?:\.\d+)?/)
  if (!match) return null
  let value = match[0].replace(/,/g, '')
  if (value.includes('.')) value = value.replace(/0+$/, '').replace(/\.$/, '') || '0'
  return value
}

function numbersIn(text: string): Set<string> {
  const found = new Set<string>()
  for (const match of text.normalize('NFKC').matchAll(/\d[\d,]*(?:\.\d+)?/g)) {
    const token = numberToken(match[0])
    if (token !== null) found.add(token)
  }
  return found
}

/** Numbers that appear in some readings but not in all of them. */
export function differingNumbers(readings: Record<string, string>): Set<string> {
  const sets = Object.values(readings).map(numbersIn)
  const differ = new Set<string>()
  for (const set of sets) {
    for (const value of set) {
      if (sets.some((other) => !other.has(value))) differ.add(value)
    }
  }
  return differ
}
