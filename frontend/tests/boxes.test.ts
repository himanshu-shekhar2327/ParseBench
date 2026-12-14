import assert from 'node:assert/strict'
import test from 'node:test'

import type { Box, BoxKind, BoxLevel, ParseResult } from '../src/lib/api.ts'
import {
  computeBadges,
  exportPanelSubtitle,
  defaultLevel,
  finestCount,
  finestCountLabel,
  finestLevel,
  isPartial,
  toPixelRect,
  visibleBoxes,
  type CompareEntry,
} from '../src/lib/boxes.ts'

function box(x0: number, y0: number, x1: number, y1: number, extra: Partial<Box> = {}): Box {
  return { page: 1, x0, y0, x1, y1, kind: 'text', level: 'line', text: '', ...extra }
}

function result(latency: number, boxes: Box[], chars: number): ParseResult {
  const levels = (['block', 'line', 'word'] as BoxLevel[]).filter((l) => boxes.some((b) => b.level === l))
  return {
    status: 'success', parser_id: 'x', parser_name: 'X', filename: 'a.pdf', format: '.pdf',
    input_bytes: 1, latency_seconds: latency, output_bytes: chars, output_characters: chars,
    output_markdown: '', boxes, box_levels: levels, boxes_note: null, table_count: null, cold_start: false,
  }
}

function done(parserId: string, r: ParseResult): CompareEntry {
  return { parserId, status: 'done', result: r }
}

const lines = (n: number) => Array.from({ length: n }, () => box(0.1, 0.1, 0.2, 0.2))
const blocks = (n: number) => Array.from({ length: n }, () => box(0.1, 0.1, 0.2, 0.2, { level: 'block' }))

test('defaultLevel prefers block, then line, then word', () => {
  assert.equal(defaultLevel(['line', 'word']), 'line')
  assert.equal(defaultLevel(['block', 'line', 'word']), 'block')
  assert.equal(defaultLevel([]), null)
})

test('finestLevel prefers word, then line, then block', () => {
  assert.equal(finestLevel(['block', 'line']), 'line')
  assert.equal(finestLevel(['block']), 'block')
  assert.equal(finestLevel([]), null)
})

test('visibleBoxes filters page, level and hidden kinds', () => {
  const keep = box(0.1, 0.1, 0.2, 0.2, { kind: 'text', level: 'line' })
  const all = [
    keep,
    box(0.1, 0.1, 0.2, 0.2, { page: 2 }),
    box(0.1, 0.1, 0.2, 0.2, { level: 'word' }),
    box(0.1, 0.1, 0.2, 0.2, { kind: 'table' }),
  ]
  assert.deepEqual(visibleBoxes(all, 1, 'line', new Set<BoxKind>(['table'])), [keep])
})

test('visibleBoxes with a null level shows nothing', () => {
  assert.deepEqual(visibleBoxes([box(0.1, 0.1, 0.2, 0.2)], 1, null, new Set()), [])
})

test('toPixelRect scales fractions to image pixels', () => {
  assert.deepEqual(toPixelRect(box(0.1, 0.1, 0.5, 0.2), 1000, 2000), { x: 100, y: 200, w: 400, h: 200 })
})

test('computeBadges ignores failed and running entries', () => {
  const entries: CompareEntry[] = [
    done('A', result(2.0, lines(10), 500)),
    done('B', result(1.0, blocks(3), 900)),
    { parserId: 'C', status: 'failed', error: 'boom' },
    { parserId: 'D', status: 'running' },
  ]
  assert.deepEqual(computeBadges(entries), { A: ['most_boxes'], B: ['fastest', 'most_text'] })
})

test('computeBadges gives ties to every tied parser', () => {
  const entries = [done('A', result(1.0, lines(5), 100)), done('B', result(1.0, lines(5), 100))]
  assert.deepEqual(computeBadges(entries), {
    A: ['fastest', 'most_boxes', 'most_text'],
    B: ['fastest', 'most_boxes', 'most_text'],
  })
})

test('computeBadges gives nothing with fewer than two successes', () => {
  const entries: CompareEntry[] = [done('A', result(1.0, lines(5), 100)), { parserId: 'B', status: 'failed' }]
  assert.deepEqual(computeBadges(entries), {})
})

test('computeBadges gives no most_boxes badge when the max is 0', () => {
  const entries = [done('A', result(1.0, [], 100)), done('B', result(2.0, [], 50))]
  assert.deepEqual(computeBadges(entries), { A: ['fastest', 'most_text'] })
})

test('computeBadges counts boxes at each parser\'s own finest level', () => {
  // A: 4 blocks + 6 lines → finest is line (6). B: 8 blocks only → 8. B wins.
  const entries = [
    done('A', result(1.0, [...blocks(4), ...lines(6)], 10)),
    done('B', result(2.0, blocks(8), 20)),
  ]
  assert.deepEqual(computeBadges(entries), { A: ['fastest'], B: ['most_boxes', 'most_text'] })
})

test('finestCount counts only the most detailed level', () => {
  assert.deepEqual(finestCount(result(1, [...blocks(4), ...lines(6)], 0)), { level: 'line', count: 6 })
  assert.deepEqual(finestCount(result(1, blocks(3), 0)), { level: 'block', count: 3 })
  assert.deepEqual(finestCount(result(1, [], 0)), { level: null, count: 0 })
})

test('finestCountLabel names the level it counted', () => {
  assert.equal(finestCountLabel(result(1, [...blocks(4), ...lines(6)], 0)), '6 lines')
  assert.equal(finestCountLabel(result(1, blocks(1), 0)), '1 block')
  assert.equal(finestCountLabel(result(1, [], 0)), '0 boxes')
})

test('computeBadges keys by entry key', () => {
  const entries: CompareEntry[] = [
    { key: 'run-1', parserId: 'liteparse', status: 'done', result: result(2.0, lines(3), 100) },
    { key: 'run-2', parserId: 'liteparse', status: 'done', result: result(1.0, lines(3), 100) },
  ]
  const badges = computeBadges(entries)
  assert.deepEqual(badges['run-2'], ['fastest', 'most_boxes', 'most_text'])
  assert.deepEqual(badges['run-1'], ['most_boxes', 'most_text'])
  assert.equal(badges.liteparse, undefined)
})

test('partial runs get no badges', () => {
  const partial = { ...result(0.5, lines(50), 2000), status: 'partial' }
  const entries: CompareEntry[] = [
    done('A', partial),
    done('B', result(2.0, lines(10), 500)),
    done('C', result(1.0, blocks(3), 900)),
  ]
  assert.deepEqual(computeBadges(entries), { B: ['most_boxes'], C: ['fastest', 'most_text'] })
  assert.deepEqual(computeBadges([done('A', partial), done('B', result(2.0, lines(10), 500))]), {})
})

test('isPartial is true only for the partial status', () => {
  assert.equal(isPartial({ status: 'partial' }), true)
  assert.equal(isPartial({ status: 'success' }), false)
})

test('exportPanelSubtitle marks a partial run in the shared image', () => {
  assert.equal(exportPanelSubtitle(result(1.5, [], 0), 12, 'block'), '1.50 s · 12 block boxes on this page')
  assert.equal(
    exportPanelSubtitle({ ...result(600.2, [], 0), cold_start: true, status: 'partial' }, 3, 'block'),
    '600.20 s (first run) · 3 block boxes on this page · partial: stopped at the time limit',
  )
})
