import test from 'node:test'
import assert from 'node:assert/strict'
import { buttons, grouped, ordered, pending, question, stateOf } from './projects.js'

const p = (name, master, more = {}) => ({ name, master, machine: '', action: null, ...more })
const all = [p('a', null), p('b', 'idle'), p('c', 'working'), p('d', 'stopped'), p('e', 'blocked'), p('f', 'idle')]

test('grouped blocked, working, idle, stopped; never started is stopped', () => {
  assert.deepEqual(grouped(all).map((g) => [g.state, g.projects.map((x) => x.name)]),
    [['blocked', ['e']], ['working', ['c']], ['idle', ['b', 'f']], ['stopped', ['a', 'd']]])
  assert.deepEqual(ordered(all).map((x) => x.name), ['e', 'c', 'b', 'f', 'a', 'd'])
  assert.equal(stateOf(p('x', undefined)), 'stopped')
})

test('buttons by state', () => {
  assert.deepEqual(buttons(p('a', 'stopped'), true), ['start'])
  for (const s of ['idle', 'working', 'blocked']) assert.deepEqual(buttons(p('a', s), true), ['stop', 'restart'])
  assert.deepEqual(buttons(p('a', 'idle'), false), [], 'no PIN, no actions')
  assert.deepEqual(buttons(p('a', 'idle', { machine: 'elsewhere' }), true), [])
  assert.deepEqual(buttons(p('a', 'working', { action: { name: 'stop', waiting: true } }), true), ['cancel'])
  assert.deepEqual(buttons(p('a', 'idle', { action: { name: 'stop', waiting: false } }), true), [])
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
