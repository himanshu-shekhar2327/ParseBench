import assert from 'node:assert/strict'
import test from 'node:test'

import {
  annotatedQuery,
  compareSelectionProblem,
  entryRunId,
  formatMatrix,
  formatRunTime,
  latestRunPerParser,
  runsQueryString,
  toCompareEntry,
  type RunSummary,
  type SavedRun,
} from '../src/lib/library.ts'
import { defaultCompareSelection } from '../src/lib/parsers.ts'
import type { CompareEntry } from '../src/lib/boxes.ts'

function run(id: number, overrides: Partial<RunSummary> = {}): RunSummary {
  return {
    id, created_at: `2026-12-07T10:0${id}:00+00:00`, document_id: 'doc-a', filename: 'a.pdf', extension: '.pdf',
    parser_id: 'liteparse', parser_name: 'LiteParse', status: 'success', error: null, latency_seconds: 1,
    cold_start: false, output_characters: 10, table_count: 0, box_count: 3, box_level: 'block',
    ...overrides,
  }
}

function saved(id: number, overrides: Partial<SavedRun> = {}): SavedRun {
  return {
    ...run(id), run_id: id, format: '.pdf', input_bytes: 100, output_bytes: 10, output_markdown: '# Hi',
    boxes: [], box_levels: [], boxes_note: null,
    ...overrides,
  } as SavedRun
}

test('runsQueryString omits empty values and keeps order', () => {
  assert.equal(
    runsQueryString({ q: 'inv', parser: '', status: 'failed', sort: 'latency', order: 'asc', limit: 50, offset: 100 }),
    'q=inv&status=failed&sort=latency&order=asc&limit=50&offset=100',
  )
  assert.equal(runsQueryString({}), '')
})

test('compareSelectionProblem explains each rule', () => {
  assert.equal(compareSelectionProblem([run(1)]), 'Select at least 2 runs.')
  assert.equal(compareSelectionProblem([1, 2, 3, 4, 5].map((id) => run(id))), 'Select at most 4 runs.')
  assert.equal(compareSelectionProblem([run(1), run(2, { document_id: 'doc-b' })]), 'Pick runs of the same document.')
  assert.equal(compareSelectionProblem([run(1), run(2)]), null)
})

test('latestRunPerParser picks newest successful run', () => {
  const runs = [
    run(1),
    run(3),
    run(4, { status: 'failed' }),
  ]
  assert.deepEqual(latestRunPerParser(runs, ['docling', 'liteparse']), [
    { parserId: 'docling', latest: null, runCount: 0 },
    { parserId: 'liteparse', latest: runs[1], runCount: 3 },
  ])
})

test('formatRunTime uses the local date', () => {
  const now = new Date(2026, 11, 7, 0, 30)
  assert.equal(formatRunTime(new Date(2026, 11, 7, 0, 5).toISOString(), now), 'Today 00:05')
  assert.equal(formatRunTime(new Date(2026, 11, 6, 23, 55).toISOString(), now), 'Yesterday 23:55')
  assert.equal(formatRunTime(new Date(2026, 11, 3, 10, 42).toISOString(), now), '3 Dec 10:42')
  assert.equal(formatRunTime(new Date(2025, 11, 3, 10, 42).toISOString(), now), '3 Dec 2025')
})

test('formatMatrix sorts by support then name', () => {
  assert.deepEqual(
    formatMatrix([
      { id: 'A', supported_formats: ['.pdf', '.docx'] },
      { id: 'B', supported_formats: ['.pdf', '.html'] },
    ]),
    [
      { format: '.pdf', parserIds: ['A', 'B'], boxes: true },
      { format: '.docx', parserIds: ['A'], boxes: false },
      { format: '.html', parserIds: ['B'], boxes: false },
    ],
  )
})

test('toCompareEntry maps success and failure', () => {
  const ok = toCompareEntry(saved(7), 'Today 10:07')
  assert.equal(ok.key, 'run-7')
  assert.equal(ok.parserId, 'liteparse')
  assert.equal(ok.label, 'Today 10:07')
  assert.equal(ok.status, 'done')
  assert.equal(ok.result?.output_markdown, '# Hi')

  const failed = toCompareEntry(saved(8, { status: 'failed', error: 'RuntimeError: boom', latency_seconds: null }), 'x')
  assert.equal(failed.status, 'failed')
  assert.equal(failed.error, 'RuntimeError: boom')
  assert.equal(failed.result, undefined)
})

test('defaultCompareSelection is local parsers only', () => {
  assert.deepEqual([...defaultCompareSelection()].sort(), ['docling', 'liteparse'])
})

test('annotatedQuery orders keys and kinds', () => {
  assert.equal(
    annotatedQuery({ format: 'zip', style: 'black', level: 'word', hidden: ['other', 'title'] }),
    'format=zip&style=black&level=word&hide=title,other',
  )
  assert.equal(annotatedQuery({ format: 'pdf', style: 'kind', level: null, hidden: [] }), 'format=pdf&style=kind')
})

test('entryRunId covers done and failed entries', () => {
  const done = (runId: number | null | undefined) =>
    ({ parserId: 'liteparse', status: 'done', result: { run_id: runId } }) as unknown as CompareEntry
  assert.equal(entryRunId(done(3)), 3)
  assert.equal(entryRunId(done(null)), null)
  assert.equal(entryRunId({ parserId: 'azure', status: 'failed', error: 'x', runId: 5 }), 5)
  assert.equal(entryRunId({ parserId: 'azure', status: 'failed', error: 'x', runId: null }), null)
  assert.equal(entryRunId({ parserId: 'azure', status: 'failed', error: 'x' }), undefined)
  assert.equal(entryRunId({ parserId: 'azure', status: 'running' }), undefined)
})

test('a saved partial run loads as a finished card', () => {
  const note = 'Docling stopped at the 10-minute limit after 6 of 40 pages. The output covers those pages only.'
  const entry = toCompareEntry(saved(9, { status: 'partial', error: note }), 'x')
  assert.equal(entry.status, 'done')
  assert.equal(entry.result?.status, 'partial')
  assert.equal(entry.result?.error, note)
  assert.equal(entry.result?.output_markdown, '# Hi')
})
