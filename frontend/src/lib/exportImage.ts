// PNG export of pages with their bounding boxes (Canvas API, no dependencies).
import type { Box, PageImage } from './api'
import { KIND_COLORS, toPixelRect } from './boxes'

export type ComparisonPanel = {
  title: string
  subtitle: string
  color: string
  page: PageImage
  boxes: Box[]
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image()
    image.onload = () => resolve(image)
    image.onerror = () => reject(new Error('Could not load the page image.'))
    image.src = src
  })
}

function withAlpha(hex: string, alpha: number): string {
  const value = hex.replace('#', '')
  const r = parseInt(value.slice(0, 2), 16)
  const g = parseInt(value.slice(2, 4), 16)
  const b = parseInt(value.slice(4, 6), 16)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

export type BoxStyle = 'kind' | 'black'

function drawBoxes(
  ctx: CanvasRenderingContext2D,
  boxes: readonly Box[],
  x: number,
  y: number,
  width: number,
  height: number,
  style: BoxStyle = 'kind',
  colorOf?: (box: Box) => string,
) {
  if (style === 'black' && !colorOf) {
    // Thin black outlines, no fill, no labels: the same width the backend draws.
    ctx.lineWidth = Math.max(2, Math.round(Math.max(width, height) / 800))
    ctx.strokeStyle = '#000000'
    for (const box of boxes) {
      const rect = toPixelRect(box, width, height)
      ctx.strokeRect(x + rect.x, y + rect.y, rect.w, rect.h)
    }
    return
  }
  ctx.lineWidth = 2
  for (const box of boxes) {
    const rect = toPixelRect(box, width, height)
    const color = colorOf ? colorOf(box) : KIND_COLORS[box.kind]
    ctx.fillStyle = withAlpha(color, 0.12)
    ctx.strokeStyle = color
    ctx.fillRect(x + rect.x, y + rect.y, rect.w, rect.h)
    ctx.strokeRect(x + rect.x, y + rect.y, rect.w, rect.h)
  }
}

/** Save a blob as a file through a temporary link. */
export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  // Revoke after the click has been handled; revoking at once can cancel large downloads.
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function download(canvas: HTMLCanvasElement, filename: string): Promise<void> {
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (!blob) {
        reject(new Error('Could not create the PNG.'))
        return
      }
      saveBlob(blob, filename)
      resolve()
    }, 'image/png')
  })
}

function context(canvas: HTMLCanvasElement): CanvasRenderingContext2D {
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('Canvas is not available in this browser.')
  return ctx
}

/** One page image with its boxes, at the page image's own resolution. `colorOf` overrides the kind colours (agreement mode). */
export async function exportPagePng(
  page: PageImage,
  boxes: Box[],
  filename: string,
  style: BoxStyle = 'kind',
  colorOf?: (box: Box) => string,
): Promise<void> {
  const image = await loadImage(page.image)
  const canvas = document.createElement('canvas')
  canvas.width = page.width_px
  canvas.height = page.height_px
  const ctx = context(canvas)
  ctx.drawImage(image, 0, 0, page.width_px, page.height_px)
  drawBoxes(ctx, boxes, 0, 0, page.width_px, page.height_px, style, colorOf)
  await download(canvas, filename)
}

const PANEL_WIDTH = 760
const HEADER_HEIGHT = 64
const GAP = 24
const PADDING = 32
const FOOTER_HEIGHT = 44

/** Several parsers' boxes on the same page, side by side, for sharing. */
export async function exportComparisonPng(
  panels: ComparisonPanel[],
  footer: string,
  filename: string,
): Promise<void> {
  if (panels.length === 0) return

  const images = await Promise.all(panels.map((panel) => loadImage(panel.page.image)))
  const columns = panels.length > 1 ? 2 : 1
  const rows = Math.ceil(panels.length / columns)
  const scaledHeights = panels.map((panel) => (panel.page.height_px / panel.page.width_px) * PANEL_WIDTH)
  const panelHeight = HEADER_HEIGHT + Math.max(...scaledHeights)

  const canvas = document.createElement('canvas')
  canvas.width = PADDING * 2 + columns * PANEL_WIDTH + (columns - 1) * GAP
  canvas.height = PADDING * 2 + rows * panelHeight + (rows - 1) * GAP + FOOTER_HEIGHT
  const ctx = context(canvas)

  ctx.fillStyle = '#f5f7fb'
  ctx.fillRect(0, 0, canvas.width, canvas.height)

  panels.forEach((panel, index) => {
    const x = PADDING + (index % columns) * (PANEL_WIDTH + GAP)
    const y = PADDING + Math.floor(index / columns) * (panelHeight + GAP)
    const imageHeight = scaledHeights[index]

    ctx.fillStyle = '#ffffff'
    ctx.fillRect(x, y, PANEL_WIDTH, panelHeight)

    ctx.fillStyle = panel.color
    ctx.fillRect(x, y, PANEL_WIDTH, HEADER_HEIGHT)
    ctx.fillStyle = '#0f172a'
    ctx.font = 'bold 22px system-ui, sans-serif'
    ctx.fillText(panel.title, x + 20, y + 30)
    ctx.font = '15px system-ui, sans-serif'
    ctx.fillText(panel.subtitle, x + 20, y + 52)

    const imageY = y + HEADER_HEIGHT
    ctx.drawImage(images[index], x, imageY, PANEL_WIDTH, imageHeight)
    drawBoxes(ctx, panel.boxes, x, imageY, PANEL_WIDTH, imageHeight)

    ctx.strokeStyle = '#e2e8f0'
    ctx.lineWidth = 1
    ctx.strokeRect(x + 0.5, y + 0.5, PANEL_WIDTH - 1, panelHeight - 1)
  })

  ctx.fillStyle = '#64748b'
  ctx.font = '15px system-ui, sans-serif'
  ctx.fillText(footer, PADDING, canvas.height - PADDING / 2 - 6)

  await download(canvas, filename)
}
