import assert from 'node:assert/strict'
import { test } from 'node:test'
import { SILENT, createLink } from './link.js'

function setup() {
  const t = { at: 1000, streams: [], status: [], ups: 0 }
  t.link = createLink({
    open: () => {
      const s = { readyState: 0, closed: false, on: {}, close() { this.closed = true }, addEventListener(n, f) { this.on[n] = f } }
      t.streams.push(s)
      return s
    },
    events: {},
    onUp: () => t.ups++,
    onStatus: (up, at) => t.status.push([up, at]),
    now: () => t.at,
  })
  t.last = () => t.streams[t.streams.length - 1]
  t.up = () => { t.last().readyState = 1; t.last().onopen() }
  t.link.restart()
  t.up()
  return t
}

test('pings keep a stream; silence replaces it, offline since the last word', () => {
  const t = setup()
  for (let i = 0; i < 5; i++) { t.at += 10000; t.last().on.ping({}); t.link.check() }
  assert.equal(t.streams.length, 1)
  const last = t.at
  t.at += SILENT + 1
  t.link.check()
  assert.equal(t.streams.length, 2)
  assert.ok(t.streams[0].closed)
  assert.deepEqual(t.status.at(-1), [false, last])
  t.up()
  assert.deepEqual(t.status.at(-1), [true, t.at])
  assert.equal(t.ups, 2)
})

test('a refused stream, which never retries by itself, is tried again', () => {
  const t = setup()
  t.last().readyState = 2
  t.last().onerror()
  t.at += SILENT + 1
  t.link.check()
  assert.equal(t.streams.length, 2)
  t.at += SILENT + 1
  t.link.check()
  assert.equal(t.streams.length, 3)
})

test('waking keeps a stream just heard and replaces a silent one', () => {
  const t = setup()
  t.at += 2000
  assert.equal(t.link.wake(), false)
  t.at += 60000
  assert.equal(t.link.wake(), true)
  assert.equal(t.streams.length, 2)
  t.streams[0].onerror()   // a replaced stream no longer says anything
  t.up()
  assert.equal(t.status.at(-1)[0], true)
})
