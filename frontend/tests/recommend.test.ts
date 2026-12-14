import assert from 'node:assert/strict'
import test from 'node:test'

import { docTypeLabel, formatCost, summaryText, type Recommendation, type RecommendationRow } from '../src/lib/recommend.ts'

function row(overrides: Partial<RecommendationRow>): RecommendationRow {
  return {
    parser_id: 'liteparse', parser_name: 'LiteParse', run_id: 1, status: 'success',
    latency_seconds: 1.234, cold_start: false, table_count: 2, agreement: 0.944,
    low_confidence: null, cost_per_page: 0, cost_document: 0, disagree_regions: 0, truncated: false,
    ...overrides,
  }
}

const REC: Recommendation = {
  document_id: 'd1',
  filename: 'invoice.pdf',
  doctype: { type: 'scanned', pages: 9, scanned_pages: 9 },
  rows: [
    row({}),
    row({ parser_id: 'azure', parser_name: 'Azure Document Intelligence', run_id: 2, latency_seconds: 4.5,
          agreement: 0.96, cost_per_page: 0.01, cost_document: 0.09 }),
    row({ parser_id: 'docling', parser_name: 'Docling', run_id: 3, status: 'failed', latency_seconds: null,
          agreement: null, table_count: null }),
  ],
  verdict: {
    parser_id: 'azure',
    headline: 'Use Azure Document Intelligence for documents like this one.',
    reasons: ['It agrees most with the other parsers: 96%.', 'It found 2 tables.'],
    alternative: 'LiteParse agrees almost as well (94%) and is free: pick it if cost matters.',
  },
  caveats: ['Agreement means the parsers read the same text, not that the text is right. Check the red areas on the page.'],
}

test('formatCost', () => {
  assert.equal(formatCost(0), 'Free')
  assert.equal(formatCost(0.01), '≈$0.0100')
  assert.equal(formatCost(0.00125), '≈$0.0013')
  assert.equal(formatCost(null), '—')
})

test('docTypeLabel', () => {
  assert.equal(docTypeLabel({ type: 'scanned', pages: 9, scanned_pages: 9 }, '.pdf'), 'Scanned (all 9 pages)')
  assert.equal(docTypeLabel({ type: 'scanned', pages: 1, scanned_pages: 1 }, '.pdf'), 'Scanned')
  assert.equal(docTypeLabel({ type: 'mixed', pages: 9, scanned_pages: 3 }, '.pdf'), 'Mixed: 3 of 9 pages scanned')
  assert.equal(docTypeLabel({ type: 'digital', pages: 2, scanned_pages: 0 }, '.pdf'), 'Digital (text layer on every page)')
  assert.equal(docTypeLabel({ type: 'scanned', pages: 1, scanned_pages: 1 }, '.png'), 'Image (read with OCR)')
  assert.equal(docTypeLabel({ type: 'digital', pages: null, scanned_pages: 0 }, '.docx'), null)
  assert.equal(docTypeLabel(null, '.pdf'), null)
})

test('summaryText', () => {
  assert.equal(summaryText(REC), [
    'ParseBench: invoice.pdf (Scanned (all 9 pages))',
    '',
    'Use Azure Document Intelligence for documents like this one.',
    '- It agrees most with the other parsers: 96%.',
    '- It found 2 tables.',
    'LiteParse agrees almost as well (94%) and is free: pick it if cost matters.',
    '',
    'LiteParse: Success, 1.2 s, Free per page, agreement 94%',
    'Azure Document Intelligence: Success, 4.5 s, ≈$0.0100 per page, agreement 96%',
    'Docling: Failed',
    '',
    'Agreement means the parsers read the same text, not that the text is right. Check the red areas on the page.',
  ].join('\n'))
})
