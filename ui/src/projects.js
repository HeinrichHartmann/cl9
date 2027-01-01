// The projects by what their agent does, and what can be done about it (ADR 0033). The states are the status hook's.
export const STATES = ['blocked', 'working', 'idle', 'stopped']
// stopped: no agent process, never started included
export const stateOf = (p) => (STATES.includes(p.master) ? p.master : 'stopped')
export const busy = (p) => ['blocked', 'working'].includes(stateOf(p))
// In the order of STATES; within one state, the order of the list.
export const ordered = (projects) => STATES.flatMap((state) => projects.filter((p) => stateOf(p) === state))
// The dropdown: those whose agent runs, and the open project also when its agent is stopped, so it is never lost.
export function picker(projects, current) {
  const list = ordered(projects)
  const running = list.filter((p) => stateOf(p) !== 'stopped')
  if (running.some((p) => p.uuid === current)) return running
  return [...running, ...list.filter((p) => p.uuid === current).slice(0, 1)]
}

// The projects page does not move rows while it is open: the order is taken once, as keys, and kept until the page is
// loaded again or the refresh button is pressed. A project that appears meanwhile goes to the end.
export const keyOf = (p) => p.uuid + p.machine
export const freeze = (projects) => ordered(projects).map(keyOf)
export function arrange(projects, order) {
  const at = new Map(order.map((k, i) => [k, i]))
  const place = (p) => at.get(keyOf(p)) ?? order.length
  return [...projects].sort((a, b) => place(a) - place(b))
}

// What is pending on a row: what the server says, or what was just pressed here (`mine`) and it has not yet answered.
export const actionOf = (p, mine) => p.action || (mine ? { name: mine, waiting: false } : null)
// The buttons of a row: always the same three in the same places, what does not apply disabled. All of them are while
// something is pending, without a PIN, and for an agent on another machine, which is left to the command line.
export function buttons(p, enabled, mine) {
  const off = !enabled || !!p.machine || !!actionOf(p, mine)
  const stopped = stateOf(p) === 'stopped'
  return ['start', 'stop', 'restart'].map((name) => ({ name, disabled: off || (name === 'start') !== stopped }))
}
// A stop or restart that still waits for the turn can be called off.
export const cancellable = (p, enabled) => enabled && !p.machine && !!p.action?.waiting
const DOING = { start: 'starting', stop: 'stopping', restart: 'restarting' }
export function pending(p, mine) {
  const action = actionOf(p, mine)
  if (!action) return ''
  return DOING[action.name] + (action.waiting && busy(p) ? ' after this turn' : '…')
}
// `mine` has the action from the press until `send` is done, which includes fetching the list again.
export async function run(mine, uuid, name, send) {
  if (mine[uuid]) return ''
  mine[uuid] = name
  try { return await send(uuid, name) } finally { delete mine[uuid] }
}
// The question before a button's action; empty for one that needs none.
export function question(p, name) {
  if (!['stop', 'restart'].includes(name) || !busy(p)) return ''
  return `${p.name} is ${stateOf(p)}. ${name === 'stop' ? 'Stop' : 'Restart'} it after this turn?`
}
