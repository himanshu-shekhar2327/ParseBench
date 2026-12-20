import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'

import { getSiteConfig } from '../src/lib/libraryApi.ts'
import { demoNotice } from '../src/lib/site.ts'

const realFetch = globalThis.fetch

afterEach(() => {
  globalThis.fetch = realFetch
})

test('demoNotice is empty unless the server is a public demo', () => {
  assert.equal(demoNotice(null), null)
  assert.equal(demoNotice({ public_demo: false, keep_hours: null }), null)
})

test('demoNotice warns that uploads are shared and when they are deleted', () => {
  assert.equal(
    demoNotice({ public_demo: true, keep_hours: 24 }),
    "Public demo: anything you upload is visible to other visitors and is deleted after 24 hours. Don't upload private or sensitive documents.",
  )
  assert.match(demoNotice({ public_demo: true, keep_hours: 1 }) ?? '', /deleted after 1 hour\./)
})

test('demoNotice leaves out the deletion time when the server gives none', () => {
  assert.equal(
    demoNotice({ public_demo: true, keep_hours: null }),
    "Public demo: anything you upload is visible to other visitors. Don't upload private or sensitive documents.",
  )
})

test('getSiteConfig reads /api/config', async () => {
  const urls: string[] = []
  globalThis.fetch = async (input: string | URL | Request) => {
    urls.push(String(input))
    return new Response(JSON.stringify({ public_demo: true, keep_hours: 6 }), { status: 200 })
  }
  assert.deepEqual(await getSiteConfig(), { public_demo: true, keep_hours: 6 })
  assert.equal(urls.length, 1)
  assert.match(urls[0], /\/api\/config$/)
})
