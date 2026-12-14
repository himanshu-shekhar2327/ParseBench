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

/** Compare starts with the free local parsers only; cloud ones use credits. */
export function defaultCompareSelection(): Set<ParserId> {
  return new Set(PARSERS.filter((parser) => parser.execution === 'local').map((parser) => parser.id))
}
