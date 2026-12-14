import { useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, ChevronLeft, ChevronRight, Download, Eye, EyeOff, TriangleAlert, X } from 'lucide-react'

import type { Box, BoxKind, BoxLevel, PageImage } from '../lib/api'
import {
  AGREEMENT_COLORS,
  AGREEMENT_LABELS,
  AGREEMENT_NOTE,
  AGREEMENT_ORDER,
  LOW_CONFIDENCE,
  differingNumbers,
  lowConfidence,
  numberToken,
  statusByBox,
  type AgreementRegion,
  type AgreementStatus,
  type RunAgreement,
} from '../lib/agreement'
import {
  KIND_COLORS,
  KIND_LABELS,
  KIND_ORDER,
  LEVEL_LABELS,
  LEVEL_ORDER,
  defaultLevel,
  toPixelRect,
  visibleBoxes,
} from '../lib/boxes'
import { exportPagePng, saveBlob, type BoxStyle } from '../lib/exportImage'
import { annotatedFile } from '../lib/libraryApi'

type Zoom = 'fit' | 'actual' | 'large'
type ViewStyle = BoxStyle | 'agreement'

const STYLES: { value: ViewStyle; label: string }[] = [
  { value: 'kind', label: 'By type' },
  { value: 'black', label: 'Black' },
]
const AGREEMENT_STYLE: { value: ViewStyle; label: string } = { value: 'agreement', label: 'Agreement' }

const LOW_CONFIDENCE_COLOR = '#ef4444'
const NO_HIDDEN: ReadonlySet<BoxKind> = new Set()

/** The backend's page cap for the all-pages downloads. */
const DOWNLOAD_PAGE_CAP = 100

const ZOOMS: { value: Zoom; label: string }[] = [
  { value: 'fit', label: 'Fit width' },
  { value: 'actual', label: '100%' },
  { value: 'large', label: '150%' },
]

export type BoxViewerProps = {
  pages: PageImage[]
  boxes: Box[]
  levels: BoxLevel[]
  /** Why boxes are missing or partial (from the parser). */
  note?: string | null
  /** Smaller layout for compare cards: no side list, no zoom. */
  compact?: boolean
  /** Controlled page (compare mode). When onPageChange is given the parent owns navigation. */
  page?: number
  onPageChange?: (page: number) => void
  /** File name stem for the downloads. */
  downloadName?: string
  /** The saved run these boxes belong to; enables the all-pages ZIP and PDF downloads. */
  runId?: number | null
  /** The document's total page count, when more pages exist than were rendered. */
  totalPages?: number | null
  /** This run's agreement with the other runs; enables the Agreement colour mode. */
  agreement?: RunAgreement | null
  /** Names for the runs in the readings panel, keyed by run id. */
  runLabels?: Record<string, string>
}

function Segmented<T extends string>({
  options, value, onChange, small,
}: {
  options: { value: T; label: string }[]
  value: T
  onChange: (value: T) => void
  small?: boolean
}) {
  return (
    <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
      {options.map((option) => (
        <button
          key={option.value}
          onClick={() => onChange(option.value)}
          className={`rounded-md font-semibold transition ${small ? 'px-2 py-1 text-[10px]' : 'px-2.5 py-1.5 text-[11px]'} ${value === option.value ? 'bg-white text-indigo-700 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

function plural(count: number, word: string) {
  return `${count.toLocaleString()} ${word}${count === 1 ? '' : 's'}`
}

/** A reading with the numbers that differ between parsers in bold. */
function Reading({ text, differ }: { text: string; differ: ReadonlySet<string> }) {
  if (!text) return <span className="italic text-slate-400">(no text here)</span>
  return (
    <>
      {text.split(/(\s+)/).map((part, index) => {
        const number = numberToken(part)
        return number !== null && differ.has(number)
          ? <strong key={index} className="font-bold text-rose-700">{part}</strong>
          : <span key={index}>{part}</span>
      })}
    </>
  )
}

function ReadingsPanel({
  region, ownRunId, runLabels, onClose,
}: {
  region: AgreementRegion | undefined
  ownRunId: number
  runLabels?: Record<string, string>
  onClose: () => void
}) {
  const status: AgreementStatus = region?.status ?? 'unchecked'
  const readings = region?.readings
  const differ = readings ? differingNumbers(readings) : new Set<string>()
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3 text-[11px] leading-4 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 font-bold text-slate-800">
          <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: AGREEMENT_COLORS[status] }} />
          {AGREEMENT_LABELS[status]}
          {region?.numbers_differ && <span className="font-semibold text-rose-700">· numbers differ</span>}
        </span>
        <button aria-label="Close readings" onClick={onClose} className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"><X size={13} /></button>
      </div>
      {readings ? (
        <dl className="mt-2 space-y-1.5">
          {Object.entries(readings).map(([runId, text]) => (
            <div key={runId}>
              <dt className="font-semibold text-slate-500">
                {runLabels?.[runId] ?? `Run ${runId}`}{Number(runId) === ownRunId && ' (this one)'}
              </dt>
              <dd className="text-slate-800"><Reading text={text} differ={differ} /></dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="mt-1.5 text-slate-500">
          {status === 'agree' ? 'The other parsers read the same text here.' : 'Too little text here to compare.'}
        </p>
      )}
    </div>
  )
}

export default function BoxViewer({
  pages,
  boxes,
  levels,
  note,
  compact = false,
  page: controlledPage,
  onPageChange,
  downloadName = 'page',
  runId = null,
  totalPages = null,
  agreement = null,
  runLabels,
}: BoxViewerProps) {
  const [internalPage, setInternalPage] = useState(1)
  const [chosenLevel, setChosenLevel] = useState<BoxLevel | null>(null)
  const [hidden, setHidden] = useState<Set<BoxKind>>(() => new Set())
  const [hovered, setHovered] = useState<Box | null>(null)
  const [selected, setSelected] = useState<Box | null>(null)
  const [zoom, setZoom] = useState<Zoom>('fit')
  const [chosenStyle, setChosenStyle] = useState<ViewStyle>('kind')
  const [lowConfidenceOn, setLowConfidenceOn] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [exporting, setExporting] = useState<'' | 'png' | 'zip' | 'pdf'>('')
  const [exportError, setExportError] = useState('')
  const listRef = useRef<HTMLOListElement>(null)

  const hasAgreement = !!agreement && agreement.regions.length > 0
  const agreementOn = chosenStyle === 'agreement' && hasAgreement
  const boxStyle: BoxStyle = chosenStyle === 'agreement' ? 'kind' : chosenStyle
  const regions = useMemo(() => statusByBox(agreement?.regions ?? []), [agreement])
  const indexOf = useMemo(() => new Map(boxes.map((box, index) => [box, index])), [boxes])
  const low = useMemo(() => lowConfidence(boxes), [boxes])
  const lowOn = lowConfidenceOn && low !== null && !agreementOn

  const pageCount = pages.length
  const page = Math.min(Math.max(controlledPage ?? internalPage, 1), Math.max(pageCount, 1))
  const pageImage = pages.find((p) => p.page === page) ?? pages[0]
  // Agreement regions are the run's coarsest boxes; low-confidence values sit on its finest.
  const level = agreementOn
    ? defaultLevel(levels)
    : lowOn
      ? low!.level
      : chosenLevel && levels.includes(chosenLevel) ? chosenLevel : defaultLevel(levels)
  const activeHidden = agreementOn ? NO_HIDDEN : hidden

  const shown = useMemo(() => visibleBoxes(boxes, page, level, activeHidden), [boxes, page, level, activeHidden])
  const levelBoxes = useMemo(() => boxes.filter((b) => b.level === level), [boxes, level])
  const kindsPresent = KIND_ORDER.filter((kind) => levelBoxes.some((b) => b.kind === kind))
  const activeSelected = selected && shown.includes(selected) ? selected : null
  const activeHovered = hovered && shown.includes(hovered) ? hovered : null

  useEffect(() => {
    if (!activeSelected || !listRef.current) return
    const index = shown.indexOf(activeSelected)
    listRef.current.querySelector(`[data-index="${index}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [activeSelected, shown])

  function regionOf(box: Box): AgreementRegion | undefined {
    const index = indexOf.get(box)
    return index === undefined ? undefined : regions.get(index)
  }

  function statusOf(box: Box): AgreementStatus {
    return regionOf(box)?.status ?? 'unchecked'
  }

  function isLow(box: Box): boolean {
    return lowOn && box.confidence !== undefined && box.confidence < LOW_CONFIDENCE
  }

  function colorOf(box: Box): string {
    if (agreementOn) return AGREEMENT_COLORS[statusOf(box)]
    if (isLow(box)) return LOW_CONFIDENCE_COLOR
    return boxStyle === 'black' ? '#000000' : KIND_COLORS[box.kind]
  }

  function chooseStyle(style: ViewStyle) {
    setChosenStyle(style)
    if (style === 'agreement') setLowConfidenceOn(false)
  }

  function toggleLowConfidence() {
    if (!lowConfidenceOn && chosenStyle === 'agreement') setChosenStyle('kind')
    setLowConfidenceOn(!lowConfidenceOn)
  }

  function goTo(next: number) {
    const clamped = Math.min(Math.max(next, 1), pageCount)
    if (onPageChange) onPageChange(clamped)
    else setInternalPage(clamped)
  }

  function toggleKind(kind: BoxKind) {
    setHidden((current) => {
      const next = new Set(current)
      if (next.has(kind)) next.delete(kind)
      else next.add(kind)
      return next
    })
  }

  async function downloadPng() {
    if (!pageImage) return
    setMenuOpen(false)
    setExporting('png')
    setExportError('')
    try {
      await exportPagePng(pageImage, shown, `${downloadName}-page-${page}.png`, boxStyle, agreementOn || lowOn ? colorOf : undefined)
    } catch (e) {
      setExportError(e instanceof Error ? e.message : 'Could not save the PNG.')
    } finally {
      setExporting('')
    }
  }

  /** Every page (up to the cap) drawn on the server, following the current style, level and kinds. */
  async function downloadAll(format: 'zip' | 'pdf') {
    if (runId == null) return
    setMenuOpen(false)
    setExporting(format)
    setExportError('')
    const filename = `${downloadName}-bbox.${format}`
    try {
      const file = await annotatedFile(runId, { format, style: boxStyle, level, hidden: [...activeHidden] }, filename)
      saveBlob(file, filename)
    } catch (e) {
      setExportError(e instanceof Error ? e.message : 'Could not prepare the download.')
    } finally {
      setExporting('')
    }
  }

  if (!pageImage) {
    return <p className="text-xs text-slate-500">No page images to show.</p>
  }

  const pageBoxCount = boxes.filter((b) => b.page === page && b.level === level).length
  const emptyMessage =
    boxes.length === 0
      ? note || 'This parser returned no boxes for this document.'
      : pageBoxCount === 0
        ? 'No boxes on this page at this level.'
        : null
  const showPageNav = pageCount > 1 && !(compact && onPageChange)
  const imageWidth =
    compact || zoom === 'fit' ? '100%' : `${zoom === 'actual' ? pageImage.width_px : pageImage.width_px * 1.5}px`

  const levelOptions = LEVEL_ORDER.filter((l) => levels.includes(l)).map((l) => ({ value: l, label: LEVEL_LABELS[l] }))
  const styleOptions = hasAgreement ? [...STYLES, AGREEMENT_STYLE] : STYLES
  const styleNote = agreementOn
    ? 'This page: agreement colours · All pages: coloured by type'
    : boxStyle === 'black' ? 'Black outlines' : 'Coloured by type'
  const statusCounts = AGREEMENT_ORDER.map((status) => ({ status, count: shown.filter((b) => statusOf(b) === status).length }))
  const pill = compact ? 'px-2 py-0.5 text-[10px]' : 'px-2.5 py-1 text-[11px]'

  return (
    <div className={compact ? 'space-y-2' : 'space-y-3'}>
      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-2">
        {showPageNav && (
          <div className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white p-0.5">
            <button aria-label="Previous page" disabled={page <= 1} onClick={() => goTo(page - 1)} className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30"><ChevronLeft size={15} /></button>
            <span className="px-1 text-[11px] font-semibold tabular-nums text-slate-700">Page {page} of {pageCount}</span>
            <button aria-label="Next page" disabled={page >= pageCount} onClick={() => goTo(page + 1)} className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 disabled:opacity-30"><ChevronRight size={15} /></button>
          </div>
        )}
        {levelOptions.length > 1 && level && !agreementOn && !lowOn && (
          <Segmented small={compact} options={levelOptions} value={level} onChange={setChosenLevel} />
        )}
        {!compact && <Segmented options={ZOOMS} value={zoom} onChange={setZoom} />}
        <Segmented small={compact} options={styleOptions} value={agreementOn ? 'agreement' : boxStyle} onChange={chooseStyle} />
        {low && (
          <button
            onClick={toggleLowConfidence}
            aria-pressed={lowOn}
            title={`Outline ${LEVEL_LABELS[low.level].toLowerCase()} the parser read with under ${LOW_CONFIDENCE * 100}% confidence`}
            className={`inline-flex items-center gap-1 rounded-lg border font-semibold transition ${compact ? 'px-2 py-1 text-[10px]' : 'px-2.5 py-1.5 text-[11px]'} ${lowOn ? 'border-rose-200 bg-rose-50 text-rose-700' : 'border-slate-200 bg-white text-slate-500 hover:text-slate-800'}`}
          >
            <TriangleAlert size={compact ? 11 : 12} /> Low confidence
          </button>
        )}
        <div className="relative ml-auto">
          <button
            onClick={() => setMenuOpen((open) => !open)}
            disabled={!!exporting}
            aria-expanded={menuOpen}
            aria-haspopup="menu"
            className={`inline-flex items-center gap-1.5 rounded-lg bg-slate-900 font-semibold text-white hover:bg-slate-700 disabled:opacity-50 ${compact ? 'px-2 py-1 text-[10px]' : 'px-3 py-2 text-[11px]'}`}
          >
            <Download size={compact ? 12 : 14} />
            {exporting ? (exporting === 'png' ? 'Saving…' : 'Preparing…') : 'Download'}
            <ChevronDown size={compact ? 11 : 13} />
          </button>
          {menuOpen && (
            <>
              <button aria-label="Close menu" className="fixed inset-0 z-20 cursor-default" onClick={() => setMenuOpen(false)} />
              <div role="menu" className="absolute right-0 z-30 mt-1 w-56 overflow-hidden rounded-xl border border-slate-200 bg-white py-1 text-[11px] shadow-lg">
                <button role="menuitem" onClick={downloadPng} className="block w-full px-3 py-2 text-left text-slate-700 hover:bg-slate-50">This page (PNG)</button>
                {runId != null && (
                  <>
                    <button role="menuitem" onClick={() => downloadAll('zip')} className="block w-full px-3 py-2 text-left text-slate-700 hover:bg-slate-50">
                      All pages (ZIP)
                      <span className="block text-[10px] text-slate-400">page_0001.png + page_0001_bbox.png per page</span>
                    </button>
                    <button role="menuitem" onClick={() => downloadAll('pdf')} className="block w-full px-3 py-2 text-left text-slate-700 hover:bg-slate-50">All pages (PDF)</button>
                    {(totalPages ?? pageCount) > DOWNLOAD_PAGE_CAP && (
                      <p className="border-t border-slate-100 px-3 py-1.5 text-[10px] text-slate-400">First {DOWNLOAD_PAGE_CAP} pages.</p>
                    )}
                  </>
                )}
                <p className="border-t border-slate-100 px-3 py-1.5 text-[10px] text-slate-400">
                  {styleNote} · {level ? LEVEL_LABELS[level].toLowerCase() : 'no boxes'}{agreementOn ? '' : ' · shown types only'}
                </p>
              </div>
            </>
          )}
        </div>
      </div>
      {exportError && <p role="alert" className="text-[11px] font-medium text-rose-600">{exportError}</p>}
      {lowOn && (
        <p className="text-[11px] font-medium text-rose-700">
          {plural(low!.count, low!.level)} under {LOW_CONFIDENCE * 100}% confidence{low!.count > 0 && ', outlined in red'}.
        </p>
      )}

      {/* Legend: agreement statuses, or kind toggles */}
      {agreementOn ? (
        <div className="space-y-1">
          <div className="flex flex-wrap gap-1.5">
            {statusCounts.map(({ status, count }) => (
              <span key={status} className={`inline-flex items-center gap-1.5 rounded-full font-semibold text-slate-800 ${pill}`} style={{ backgroundColor: `${AGREEMENT_COLORS[status]}1f` }}>
                <span className="h-2 w-2 rounded-full" style={{ backgroundColor: AGREEMENT_COLORS[status] }} />
                {AGREEMENT_LABELS[status]}
                <span className="tabular-nums text-slate-500">{count}</span>
              </span>
            ))}
          </div>
          <p className="text-[10px] text-slate-500">{AGREEMENT_NOTE} Click a block to compare the readings.</p>
          {agreement?.truncated && (
            <p className="text-[10px] font-medium text-amber-700">Saved before full text was kept. Run this parser again for a full comparison.</p>
          )}
        </div>
      ) : kindsPresent.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {kindsPresent.map((kind) => {
            const off = hidden.has(kind)
            const count = levelBoxes.filter((b) => b.kind === kind && b.page === page).length
            return (
              <button
                key={kind}
                onClick={() => toggleKind(kind)}
                aria-pressed={!off}
                className={`inline-flex items-center gap-1.5 rounded-full border font-semibold transition ${pill} ${off ? 'border-slate-200 bg-white text-slate-400' : 'border-transparent text-slate-800'}`}
                style={off ? undefined : { backgroundColor: `${KIND_COLORS[kind]}1f` }}
              >
                <span className="h-2 w-2 rounded-full" style={{ backgroundColor: off ? '#cbd5e1' : KIND_COLORS[kind] }} />
                {KIND_LABELS[kind]}
                {!compact && <span className="tabular-nums text-slate-500">{count}</span>}
                {!compact && (off ? <EyeOff size={11} /> : <Eye size={11} className="opacity-50" />)}
              </button>
            )
          })}
        </div>
      )}

      <div className={compact ? '' : 'grid gap-4 lg:grid-cols-[minmax(0,1fr)_260px]'}>
        {/* Page with overlay */}
        <div className={`overflow-auto rounded-xl border border-slate-200 bg-slate-100 ${compact ? 'max-h-[440px]' : 'max-h-[760px]'}`}>
          <div className="relative mx-auto" style={{ width: imageWidth }}>
            <img
              src={pageImage.image}
              alt={`Page ${page}`}
              className="block h-auto w-full select-none"
              draggable={false}
            />
            <svg
              viewBox={`0 0 ${pageImage.width_px} ${pageImage.height_px}`}
              preserveAspectRatio="none"
              className="absolute inset-0 h-full w-full"
              onMouseLeave={() => setHovered(null)}
            >
              {shown.map((box, index) => {
                const rect = toPixelRect(box, pageImage.width_px, pageImage.height_px)
                const black = boxStyle === 'black' && !agreementOn && !isLow(box)
                const color = colorOf(box)
                const isSelected = box === activeSelected
                const isHovered = box === activeHovered
                return (
                  <rect
                    key={index}
                    x={rect.x}
                    y={rect.y}
                    width={rect.w}
                    height={rect.h}
                    fill={color}
                    // Black mode has no fill; a zero-opacity fill still catches hover and clicks.
                    fillOpacity={black ? (isSelected ? 0.12 : isHovered ? 0.06 : 0) : isSelected ? 0.3 : isHovered ? 0.22 : 0.12}
                    stroke={color}
                    strokeWidth={isSelected ? 3.5 : isHovered || isLow(box) ? 2.5 : compact || black ? 1.25 : 2}
                    vectorEffect="non-scaling-stroke"
                    className="cursor-pointer transition-[fill-opacity]"
                    onMouseEnter={() => setHovered(box)}
                    onClick={() => setSelected(isSelected ? null : box)}
                  />
                )
              })}
            </svg>

            {activeHovered && (
              <div
                className="pointer-events-none absolute z-10 max-w-[280px] rounded-lg bg-slate-900/95 px-2.5 py-1.5 text-[11px] leading-4 text-white shadow-lg"
                style={{
                  left: `${Math.min(activeHovered.x0, 0.7) * 100}%`,
                  top: activeHovered.y1 > 0.85 ? undefined : `calc(${activeHovered.y1 * 100}% + 4px)`,
                  bottom: activeHovered.y1 > 0.85 ? `calc(${(1 - activeHovered.y0) * 100}% + 4px)` : undefined,
                }}
              >
                <span className="font-semibold" style={{ color: agreementOn ? AGREEMENT_COLORS[statusOf(activeHovered)] : KIND_COLORS[activeHovered.kind] }}>
                  {agreementOn ? AGREEMENT_LABELS[statusOf(activeHovered)] : KIND_LABELS[activeHovered.kind]}
                </span>
                {activeHovered.confidence !== undefined && (
                  <span className="ml-1.5 text-slate-300">{Math.round(activeHovered.confidence * 100)}% confidence</span>
                )}
                {activeHovered.text && <span className="block text-slate-200">{activeHovered.text.slice(0, 160)}</span>}
              </div>
            )}

            {emptyMessage && (
              <div className="absolute inset-x-3 top-3 rounded-lg border border-amber-200 bg-amber-50/95 px-3 py-2 text-[11px] font-medium text-amber-800 shadow-sm">
                {emptyMessage}
              </div>
            )}
          </div>
        </div>

        {/* Side list */}
        {!compact && (
          <div className="flex max-h-[760px] flex-col rounded-xl border border-slate-200 bg-white">
            <div className="border-b border-slate-100 px-3 py-2.5 text-[11px] font-bold text-slate-700">
              {shown.length} {shown.length === 1 ? 'box' : 'boxes'} on this page
            </div>
            <ol ref={listRef} className="flex-1 space-y-0.5 overflow-auto p-1.5">
              {shown.map((box, index) => (
                <li key={index} data-index={index}>
                  <button
                    onClick={() => setSelected(box === activeSelected ? null : box)}
                    onMouseEnter={() => setHovered(box)}
                    onMouseLeave={() => setHovered(null)}
                    className={`flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left text-[11px] leading-4 transition ${box === activeSelected ? 'bg-indigo-50 ring-1 ring-indigo-200' : 'hover:bg-slate-50'}`}
                  >
                    <span className="mt-1 h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: agreementOn || isLow(box) ? colorOf(box) : KIND_COLORS[box.kind] }} />
                    <span className={`line-clamp-2 ${box.text ? 'text-slate-700' : 'italic text-slate-400'}`}>
                      {box.text || `(${KIND_LABELS[box.kind].toLowerCase()}, no text)`}
                    </span>
                  </button>
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>

      {agreementOn && activeSelected && agreement && (
        <ReadingsPanel
          region={regionOf(activeSelected)}
          ownRunId={agreement.run_id}
          runLabels={runLabels}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  )
}
