export type ParserId = 'liteparse' | 'docling' | 'llamaparse' | 'azure'

export type ParserInfo = {
  id: ParserId
  name: string
  detail: string
  /** Identity colour used for cards, chart series and badges. */
  color: string
  /** Local parsers share the CPU and run one at a time in compare mode. */
  execution: 'local' | 'cloud'
}

export const PARSERS: ParserInfo[] = [
  { id: 'liteparse', name: 'LiteParse', detail: 'Fast local parsing', color: '#34d399', execution: 'local' },
  { id: 'docling', name: 'Docling', detail: 'Document understanding', color: '#60a5fa', execution: 'local' },
  { id: 'llamaparse', name: 'LlamaParse', detail: 'Cloud-based parsing', color: '#c084fc', execution: 'cloud' },
  { id: 'azure', name: 'Azure DI', detail: 'OCR and extraction', color: '#fbbf24', execution: 'cloud' },
]
