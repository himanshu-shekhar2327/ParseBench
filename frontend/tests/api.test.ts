import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'

import { ApiError, parseFile, readJson, savedRunIdOf } from '../src/lib/api.ts'
import { getRun } from '../src/lib/libraryApi.ts'

const realFetch = globalThis.fetch

afterEach(() => {
  globalThis.fetch = realFetch
})

function respondWith(status: number, body: unknown) {
  globalThis.fetch = async () => new Response(JSON.stringify(body), { status })
}

test('parseFile failure carries run_id', async () => {
  respondWith(502, { detail: 'RuntimeError: boom', run_id: 12 })
  await assert.rejects(parseFile('liteparse', new File(['x'], 'a.pdf')), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.message, 'RuntimeError: boom')
    assert.equal(error.status, 502)
    assert.equal(error.runId, 12)
    return true
  })
})

test('getRun maps 404 to ApiError', async () => {
  respondWith(404, { detail: 'Run not found.' })
  await assert.rejects(getRun(99), (error: unknown) => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.status, 404)
    assert.equal(error.message, 'Run not found.')
    assert.equal(error.runId, null)
    return true
  })
})

test('readJson resolves 204 to undefined', async () => {
  assert.equal(await readJson(new Response(null, { status: 204 })), undefined)
})

test('savedRunIdOf tells saved, not saved and not attempted apart', () => {
  assert.equal(savedRunIdOf(new ApiError('RuntimeError: boom', 502, 7)), 7)
  assert.equal(savedRunIdOf(new ApiError('Timed out', 504, null)), null) // a save was due but failed
  assert.equal(savedRunIdOf(new ApiError('Unsupported format', 415, null)), undefined) // rejected, never saved
  assert.equal(savedRunIdOf(new TypeError('Failed to fetch')), undefined)
})
