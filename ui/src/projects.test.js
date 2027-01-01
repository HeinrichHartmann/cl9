import test from 'node:test'
import assert from 'node:assert/strict'
import { arrange, buttons, cancellable, freeze, keyOf, ordered, pending, question, run, stateOf } from './projects.js'

const p = (name, master, more = {}) => ({ name, master, machine: '', action: null, ...more })
const all = [p('a', null), p('b', 'idle'), p('c', 'working'), p('d', 'stopped'), p('e', 'blocked'), p('f', 'idle')]

const names = (list) => list.map((x) => x.name)
const row = (name, master, more) => p(name, master, { uuid: 'u-' + name, ...more })
const shown = (x, enabled, mine) => buttons(x, enabled, mine).map((b) => b.name + (b.disabled ? ' (off)' : ''))

test('ordered blocked, working, idle, stopped; never started is stopped', () => {
  assert.deepEqual(names(ordered(all)), ['e', 'c', 'b', 'f', 'a', 'd'])
  assert.equal(stateOf(p('x', undefined)), 'stopped')
})

test('the order is frozen until taken again', () => {
  const before = [row('a', 'stopped'), row('b', 'idle'), row('c', 'working')]
  const order = freeze(before)
  assert.deepEqual(names(arrange(before, order)), ['c', 'b', 'a'])
  const after = [row('a', 'idle'), row('b', 'stopped'), row('c', 'idle')]
  assert.deepEqual(names(arrange(after, order)), ['c', 'b', 'a'], 'no state change moves a row')
  assert.deepEqual(names(arrange(after, freeze(after))), ['a', 'c', 'b'], 'a reload does')
  assert.deepEqual(names(arrange([row('new', 'blocked'), ...after.slice(1)], order)), ['c', 'b', 'new'], 'added at the end, removed gone')
})

test('a state change updates the row in place: same keys, same places, new state', () => {
  const before = [row('a', 'idle'), row('b', 'idle')]
  const order = freeze(before)
  const after = arrange([row('a', 'stopped'), row('b', 'idle')], order)
  assert.deepEqual(after.map(keyOf), arrange(before, order).map(keyOf))
  assert.deepEqual(after.map(stateOf), ['stopped', 'idle'])
})

test('buttons by state', () => {
  assert.deepEqual(shown(p('a', 'stopped'), true), ['start'])
  for (const s of ['idle', 'working', 'blocked']) assert.deepEqual(shown(p('a', s), true), ['stop', 'restart'])
  assert.deepEqual(shown(p('a', 'idle'), false), [], 'no PIN, no actions')
  assert.deepEqual(shown(p('a', 'idle', { machine: 'elsewhere' }), true), [])
})

test('buttons are disabled while an action is pending', () => {
  assert.deepEqual(shown(p('a', 'idle'), true, 'stop'), ['stop (off)', 'restart (off)'], 'pressed, not answered yet')
  assert.deepEqual(shown(p('a', 'stopped'), true, 'start'), ['start (off)'])
  const working = p('a', 'working', { action: { name: 'stop', waiting: true } })
  assert.deepEqual(shown(working, true), ['stop (off)', 'restart (off)'])
  assert.ok(cancellable(working, true))
  assert.deepEqual(shown(p('a', 'stopped', { action: { name: 'restart', waiting: false } }), true), ['stop (off)', 'restart (off)'],
    'the buttons do not change half way through a restart')
  assert.ok(!cancellable(p('a', 'idle', { action: { name: 'stop', waiting: false } }), true))
  assert.equal(pending(p('a', 'idle'), 'stop'), 'stopping…')
})

test('pending from the press until the answer, also when it fails; no second press', async () => {
  const mine = {}
  let answer
  const calls = []
  const send = (uuid, name) => { calls.push(name); return new Promise((r, j) => { answer = { ok: r, fail: j } }) }
  const first = run(mine, 'u', 'stop', send)
  assert.equal(mine.u, 'stop', 'at once')
  assert.equal(await run(mine, 'u', 'restart', send), '')
  assert.deepEqual(calls, ['stop'])
  answer.ok('refused')
  assert.equal(await first, 'refused')
  assert.deepEqual(mine, {})
  const second = run(mine, 'u', 'start', send)
  answer.fail(new Error('gone'))
  await assert.rejects(second)
  assert.deepEqual(mine, {})
})

test('what is pending', () => {
  const a = (name, waiting) => ({ action: { name, waiting } })
  assert.equal(pending(p('a', 'working', a('stop', true))), 'stopping after this turn')
  assert.equal(pending(p('a', 'blocked', a('restart', true))), 'restarting after this turn')
  assert.equal(pending(p('a', 'idle', a('stop', true))), 'stopping…')
  assert.equal(pending(p('a', 'stopped', a('start', false))), 'starting…')
  assert.equal(pending(p('a', 'idle')), '')
})

test('asks before stopping or restarting a busy agent only', () => {
  assert.match(question(p('a', 'working'), 'stop'), /a is working/)
  assert.match(question(p('a', 'blocked'), 'restart'), /Restart it after this turn/)
  assert.equal(question(p('a', 'idle'), 'stop'), '')
  assert.equal(question(p('a', 'stopped'), 'start'), '')
})
