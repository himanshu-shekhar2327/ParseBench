import assert from 'node:assert/strict'
import test from 'node:test'

import { formatElapsed, PARSE_TIME_LIMIT_MINUTES, SLOW_PARSE_NOTE, SLOW_PARSE_SECONDS } from '../src/lib/elapsed.ts'

test('formatElapsed shows minutes and two-digit seconds', () => {
  assert.equal(formatElapsed(0), '0:00')
  assert.equal(formatElapsed(42), '0:42')
  assert.equal(formatElapsed(725), '12:05')
})

test('formatElapsed never goes below zero', () => {
  assert.equal(formatElapsed(-3), '0:00')
})

test('the slow note comes at 2 minutes and names the 10-minute limit', () => {
  assert.equal(SLOW_PARSE_SECONDS, 120)
  assert.equal(PARSE_TIME_LIMIT_MINUTES, 10)
  assert.equal(
    SLOW_PARSE_NOTE,
    'Still parsing after 2 minutes. Scanned pages need OCR, which is slow on a CPU. '
      + 'Every parser stops at 10 minutes; Docling keeps the pages it finished.',
  )
})
