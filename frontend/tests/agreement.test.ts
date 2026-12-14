import assert from 'node:assert/strict'
import test from 'node:test'

import {
  AGREEMENT_COLORS,
  agreementRunIds,
  differingNumbers,
  formatAgreement,
  lowConfidence,
  numberToken,
  statusByBox,
  type AgreementRegion,
} from '../src/lib/agreement.ts'
import type { Box, ParseResult } from '../src/lib/api.ts'
import type { CompareEntry } from '../src/lib/boxes.ts'

function done(runId: number | null): CompareEntry {
  return { parserId: 'liteparse', status: 'done', result: { run_id: runId } as ParseResult }
}

function word(confidence?: number, level: Box['level'] = 'word'): Box {
  const box: Box = { page: 1, x0: 0, y0: 0, x1: 0.1, y1: 0.1, kind: 'text', level, text: 'x' }
  return confidence === undefined ? box : { ...box, confidence }
}

test('agreementRunIds waits for running entries and needs two saved runs', () => {
  assert.equal(agreementRunIds([done(12), { parserId: 'azure', status: 'running' }]), null)
  assert.equal(agreementRunIds([done(12), { parserId: 'azure', status: 'queued' }]), null)
  assert.equal(agreementRunIds([done(12), done(null)]), null)
  assert.deepEqual(
    agreementRunIds([done(12), done(13), { parserId: 'azure', status: 'failed', error: 'x', runId: 14 }]),
    [12, 13],
  )
})

test('formatAgreement', () => {
  assert.equal(formatAgreement(0.944), '94%')
  assert.equal(formatAgreement(1), '100%')
  assert.equal(formatAgreement(null), '—')
  assert.equal(formatAgreement(undefined), '—')
})

test('statusByBox maps regions by box index', () => {
  const regions: AgreementRegion[] = [
    { box_index: 3, status: 'disagree', numbers_differ: true, readings: { '1': 'a', '2': 'b' } },
    { box_index: 0, status: 'agree', numbers_differ: false },
  ]
  const map = statusByBox(regions)
  assert.equal(map.get(3)?.status, 'disagree')
  assert.equal(map.get(0)?.status, 'agree')
  assert.equal(map.get(1), undefined)
})

test('agreement colours match the backend', () => {
  assert.deepEqual(AGREEMENT_COLORS, { agree: '#10b981', mixed: '#f59e0b', disagree: '#ef4444', unchecked: '#94a3b8' })
})

test('lowConfidence counts the finest level with confidence under 0.8', () => {
  const boxes = [word(0.5), word(0.79), word(0.8), word(0.95), word(0.1, 'line'), word(undefined, 'block')]
  assert.deepEqual(lowConfidence(boxes), { level: 'word', count: 2 })
  assert.deepEqual(lowConfidence([word(0.5, 'line'), word(0.9, 'line'), word()]), { level: 'line', count: 1 })
  assert.equal(lowConfidence([word(), word(undefined, 'line')]), null)
})

test('numberToken normalises like the backend', () => {
  assert.equal(numberToken('$4,520.00'), '4520')
  assert.equal(numberToken('1.50,'), '1.5')
  assert.equal(numberToken('0.0'), '0')
  assert.equal(numberToken('Total'), null)
})

test('differingNumbers finds numbers missing from some reading', () => {
  assert.deepEqual(
    differingNumbers({ '1': 'Total 4,520.00', '2': 'Total 4,620', '3': 'Total $4520' }),
    new Set(['4520', '4620']),
  )
  assert.deepEqual(differingNumbers({ '1': 'Total 4,520.00', '2': 'TOTAL $4520' }), new Set())
})
