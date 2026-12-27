import { test } from 'node:test'
import assert from 'node:assert/strict'

import { defaultCompareSelection, isReady, keepReady, readyParser, readyParserIds, type ParserId } from '../src/lib/parsers.ts'

const status = (id: string, configured: boolean) => ({ id, configured })
// What a LiteParse-only server (e.g. Render's free plan) reports.
const liteOnly = [status('liteparse', true), status('docling', false), status('llamaparse', false), status('azure', false)]
const sorted = (ids: Set<ParserId>) => [...ids].sort()

test('readyParserIds keeps only the parsers the server can run', () => {
  assert.deepEqual(sorted(readyParserIds(liteOnly)!), ['liteparse'])
})

test('readyParserIds is null while the server has not answered', () => {
  assert.equal(readyParserIds(null), null)
})

test('readyParserIds ignores parsers the app does not know', () => {
  assert.deepEqual(sorted(readyParserIds([status('liteparse', true), status('mystery', true)])!), ['liteparse'])
})

test('every parser counts as ready until the server answers', () => {
  assert.equal(isReady('azure', null), true)
  assert.equal(isReady('azure', new Set(['liteparse'])), false)
})

test('Compare starts with the local parsers the server can run', () => {
  assert.deepEqual(sorted(defaultCompareSelection(readyParserIds(liteOnly))), ['liteparse'])
  assert.deepEqual(sorted(defaultCompareSelection(null)), ['docling', 'liteparse'])
})

test('keepReady drops parsers the server cannot run', () => {
  const ready = new Set<ParserId>(['liteparse', 'azure'])
  assert.deepEqual(sorted(keepReady(new Set<ParserId>(['docling', 'azure']), ready)), ['azure'])
})

test('keepReady falls back to the default when nothing chosen can run', () => {
  assert.deepEqual(sorted(keepReady(new Set<ParserId>(['docling']), readyParserIds(liteOnly))), ['liteparse'])
})

test('readyParser keeps a parser the server can run', () => {
  assert.equal(readyParser('docling', null), 'docling')
  assert.equal(readyParser('azure', new Set<ParserId>(['liteparse', 'azure'])), 'azure')
})

test('readyParser switches to the first parser the server can run', () => {
  assert.equal(readyParser('docling', readyParserIds(liteOnly)), 'liteparse')
})

test('readyParser keeps the choice when the server can run nothing', () => {
  assert.equal(readyParser('docling', new Set()), 'docling')
})
