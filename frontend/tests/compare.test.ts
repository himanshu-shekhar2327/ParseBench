import assert from 'node:assert/strict'
import test from 'node:test'

import { runCompare, type RunTask, type RunUpdate } from '../src/lib/compare.ts'

type Span = { start: number; end: number }

function harness(delays: Record<string, number>, options: { fail?: string[]; onFinish?: (id: string) => void } = {}) {
  const spans: Record<string, Span> = {}
  const updates: [string, RunUpdate<string>][] = []

  const run = (id: string) =>
    new Promise<string>((resolve, reject) => {
      const start = performance.now()
      setTimeout(() => {
        spans[id] = { start, end: performance.now() }
        options.onFinish?.(id)
        if (options.fail?.includes(id)) reject(new Error('boom'))
        else resolve(id.toUpperCase())
      }, delays[id])
    })

  const onUpdate = (id: string, update: RunUpdate<string>) => {
    updates.push([id, update])
  }

  return { spans, updates, run, onUpdate }
}

const TASKS: RunTask[] = [
  { id: 'L1', execution: 'local' },
  { id: 'L2', execution: 'local' },
  { id: 'C1', execution: 'cloud' },
  { id: 'C2', execution: 'cloud' },
]

test('local tasks never overlap; cloud tasks start immediately', async () => {
  const h = harness({ L1: 50, L2: 50, C1: 80, C2: 80 })
  await runCompare(TASKS, h.run, h.onUpdate)

  assert.ok(h.spans.L2.start >= h.spans.L1.end, 'L2 started before L1 finished')
  assert.ok(h.spans.C1.start < h.spans.L1.end, 'C1 waited for a local task')
  assert.ok(h.spans.C2.start < h.spans.L1.end, 'C2 waited for a local task')
})

test('a failing task does not stop the others', async () => {
  const h = harness({ L1: 10, L2: 10, C1: 10, C2: 10 }, { fail: ['L1'] })
  await runCompare(TASKS, h.run, h.onUpdate) // must not reject

  const final = Object.fromEntries(h.updates.filter(([, u]) => u.status !== 'running'))
  const l1 = final.L1
  assert.ok(l1.status === 'failed')
  assert.equal(l1.error, 'boom')
  // The thrown error travels with the update, so callers can read e.g. the saved run id.
  assert.ok(l1.cause instanceof Error && l1.cause.message === 'boom')
  assert.deepEqual(final.L2, { status: 'done', value: 'L2' })
  assert.deepEqual(final.C1, { status: 'done', value: 'C1' })
  assert.deepEqual(final.C2, { status: 'done', value: 'C2' })
})

test('cancel stops new local starts and later updates', async () => {
  let cancelled = false
  const h = harness({ L1: 20, L2: 20, C1: 60 }, {
    onFinish: (id) => {
      if (id === 'L1') cancelled = true
    },
  })
  const tasks = TASKS.filter((t) => t.id !== 'C2')
  await runCompare(tasks, h.run, h.onUpdate, () => cancelled)

  assert.equal(h.spans.L2, undefined, 'L2 started after cancel')
  assert.deepEqual(
    h.updates.map(([id, u]) => `${id}:${u.status}`).sort(),
    ['C1:running', 'L1:running'],
  )
})

test('emits running before done for each task', async () => {
  const h = harness({ L1: 5, L2: 5, C1: 5, C2: 5 })
  await runCompare(TASKS, h.run, h.onUpdate)

  for (const task of TASKS) {
    const statuses = h.updates.filter(([id]) => id === task.id).map(([, u]) => u.status)
    assert.deepEqual(statuses, ['running', 'done'], task.id)
  }
})
