// Pure helpers for bounding boxes and compare badges.
// Only type imports here, so `node --test` can load this file directly.
import type { Box, BoxKind, BoxLevel, ParseResult } from './api.ts'

export const KIND_COLORS: Record<BoxKind, string> = {
  title: '#6366f1',
  text: '#0ea5e9',
  table: '#10b981',
  figure: '#f59e0b',
  list: '#ec4899',
  header_footer: '#94a3b8',
  other: '#64748b',
}

export const KIND_LABELS: Record<BoxKind, string> = {
  title: 'Titles',
  text: 'Text',
  table: 'Tables',
  figure: 'Figures',
  list: 'Lists',
  header_footer: 'Header/footer',
  other: 'Other',
}

export const KIND_ORDER: BoxKind[] = ['title', 'text', 'table', 'figure', 'list', 'header_footer', 'other']
export const LEVEL_ORDER: BoxLevel[] = ['block', 'line', 'word']

export const LEVEL_LABELS: Record<BoxLevel, string> = {
  block: 'Blocks',
  line: 'Lines',
  word: 'Words',
}

/** The level to show first: the coarsest one available. */
export function defaultLevel(levels: readonly BoxLevel[]): BoxLevel | null {
  return LEVEL_ORDER.find((level) => levels.includes(level)) ?? null
}

/** The most detailed level available. */
export function finestLevel(levels: readonly BoxLevel[]): BoxLevel | null {
  return [...LEVEL_ORDER].reverse().find((level) => levels.includes(level)) ?? null
}

export function visibleBoxes(
  boxes: readonly Box[],
  page: number,
  level: BoxLevel | null,
  hidden: ReadonlySet<BoxKind>,
): Box[] {
  if (level === null) return []
  return boxes.filter((box) => box.page === page && box.level === level && !hidden.has(box.kind))
}

export function toPixelRect(box: Box, widthPx: number, heightPx: number) {
  return {
    x: box.x0 * widthPx,
    y: box.y0 * heightPx,
    w: (box.x1 - box.x0) * widthPx,
    h: (box.y1 - box.y0) * heightPx,
  }
}

/**
 * Boxes at the parser's most detailed level only. Adding levels together
 * would count the same text two or three times (block + line + word).
 */
export function finestCount(result: Pick<ParseResult, 'boxes' | 'box_levels'>): {
  level: BoxLevel | null
  count: number
} {
  const level = finestLevel(result.box_levels)
  return { level, count: level === null ? 0 : result.boxes.filter((box) => box.level === level).length }
}

/** e.g. "34 words", "1 block", "0 boxes". */
export function finestCountLabel(result: Pick<ParseResult, 'boxes' | 'box_levels'>): string {
  const { level, count } = finestCount(result)
  if (level === null) return '0 boxes'
  return `${count.toLocaleString()} ${level}${count === 1 ? '' : 's'}`
}

export function countByLevel(boxes: readonly Box[]): Partial<Record<BoxLevel, number>> {
  const counts: Partial<Record<BoxLevel, number>> = {}
  for (const box of boxes) counts[box.level] = (counts[box.level] ?? 0) + 1
  return counts
}

export type Badge = 'fastest' | 'most_boxes' | 'most_text'

export const BADGE_LABELS: Record<Badge, string> = {
  fastest: 'Fastest',
  most_boxes: 'Most detailed boxes',
  most_text: 'Most text',
}

export type CompareEntry = {
  /** Card identity; defaults to parserId. Saved comparisons use `run-<id>`. */
  key?: string
  /** Shown under the parser name, e.g. when the run was made. */
  label?: string
  parserId: string
  status: 'queued' | 'running' | 'done' | 'failed'
  /** When the parse started (Date.now()), set while it runs. */
  startedAt?: number
  result?: ParseResult
  error?: string
  /** A failed run's saved id; null when saving it failed (see savedRunIdOf). */
  runId?: number | null
}

/** A run that stopped at the time limit and kept only the pages it finished. */
export function isPartial(result: Pick<ParseResult, 'status'>): boolean {
  return result.status === 'partial'
}

/** The line under a parser's panel in the exported comparison image. */
export function exportPanelSubtitle(
  result: Pick<ParseResult, 'latency_seconds' | 'cold_start' | 'status'>,
  boxesOnPage: number,
  level: BoxLevel | null,
): string {
  const time = `${result.latency_seconds.toFixed(2)} s${result.cold_start ? ' (first run)' : ''}`
  const subtitle = `${time} · ${boxesOnPage} ${level ?? ''} boxes on this page`
  return isPartial(result) ? `${subtitle} · partial: stopped at the time limit` : subtitle
}

/**
 * Badges for finished parsers. Ties go to every tied parser; with fewer than
 * two successes nobody gets a badge; a "most" badge needs a value above 0.
 * Partial runs stopped early, so they never get a badge.
 */
export function computeBadges(entries: readonly CompareEntry[]): Record<string, Badge[]> {
  const finished = entries.filter(
    (entry): entry is CompareEntry & { result: ParseResult } =>
      entry.status === 'done' && !!entry.result && !isPartial(entry.result),
  )
  if (finished.length < 2) return {}

  const badges: Record<string, Badge[]> = {}

  function award(badge: Badge, score: (result: ParseResult) => number, best: 'min' | 'max') {
    const scores = finished.map((entry) => score(entry.result))
    const target = best === 'min' ? Math.min(...scores) : Math.max(...scores)
    if (best === 'max' && target <= 0) return
    finished.forEach((entry, index) => {
      if (scores[index] === target) (badges[entry.key ?? entry.parserId] ??= []).push(badge)
    })
  }

  award('fastest', (result) => result.latency_seconds, 'min')
  award('most_boxes', (result) => finestCount(result).count, 'max')
  award('most_text', (result) => result.output_characters, 'max')

  return badges
}
