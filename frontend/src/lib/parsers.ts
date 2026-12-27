export type ParserId = 'liteparse' | 'docling' | 'llamaparse' | 'azure'

export type ParserInfo = {
  id: ParserId
  name: string
  detail: string
  /** Identity colour used for cards, accents and badges. */
  color: string
  /**
   * Darker step of the same hue for chart marks on white: the identity
   * colours are too light for marks (contrast < 3:1). Validated with the
   * dataviz palette checker; parsers are always named on the axis too, so
   * colour is never the only cue.
   */
  chartColor: string
  /** Local parsers share the CPU and run one at a time in compare mode. */
  execution: 'local' | 'cloud'
}

export const PARSERS: ParserInfo[] = [
  { id: 'liteparse', name: 'LiteParse', detail: 'Fast local parsing', color: '#34d399', chartColor: '#059669', execution: 'local' },
  { id: 'docling', name: 'Docling', detail: 'Document understanding', color: '#60a5fa', chartColor: '#2563eb', execution: 'local' },
  { id: 'llamaparse', name: 'LlamaParse', detail: 'Cloud-based parsing', color: '#c084fc', chartColor: '#9333ea', execution: 'cloud' },
  { id: 'azure', name: 'Azure DI', detail: 'OCR and extraction', color: '#fbbf24', chartColor: '#d97706', execution: 'cloud' },
]

/**
 * The parsers this server can run (GET /api/parsers), or null while it has not
 * answered. A deployment may have only some of them, e.g. LiteParse alone.
 */
export function readyParserIds(statuses: { id: string; configured: boolean }[] | null): Set<ParserId> | null {
  if (!statuses) return null
  return new Set(PARSERS.filter((p) => statuses.some((s) => s.id === p.id && s.configured)).map((p) => p.id))
}

/** Every parser is offered until the server says which ones it can run. */
export function isReady(id: ParserId, ready: Set<ParserId> | null): boolean {
  return ready === null || ready.has(id)
}

/** Compare starts with the free local parsers the server can run; cloud ones use credits. */
export function defaultCompareSelection(ready: Set<ParserId> | null = null): Set<ParserId> {
  return new Set(PARSERS.filter((p) => p.execution === 'local' && isReady(p.id, ready)).map((p) => p.id))
}

/** The selection without parsers the server can't run, or the default if none are left. */
export function keepReady(selection: Set<ParserId>, ready: Set<ParserId> | null): Set<ParserId> {
  const kept = new Set([...selection].filter((id) => isReady(id, ready)))
  return kept.size ? kept : defaultCompareSelection(ready)
}

/** The current parser if the server can run it, else the first one it can. */
export function readyParser(current: string, ready: Set<ParserId> | null): string {
  if (ready === null || ready.has(current as ParserId)) return current
  return PARSERS.find((p) => ready.has(p.id))?.id ?? current
}
