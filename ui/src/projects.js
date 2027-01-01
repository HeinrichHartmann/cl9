// The projects by what their agent does, and what can be done about it (ADR 0033). The states are the status hook's.
export const STATES = ['blocked', 'working', 'idle', 'stopped']
// stopped: no agent process, never started included
export const stateOf = (p) => (STATES.includes(p.master) ? p.master : 'stopped')
export const busy = (p) => ['blocked', 'working'].includes(stateOf(p))
// In the order of STATES; within one state, the order of the list.
export const ordered = (projects) => STATES.flatMap((state) => projects.filter((p) => stateOf(p) === state))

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
// The buttons of a row: while something is pending, those that were pressed from, disabled. An agent on another machine is
// left to the command line.
export function buttons(p, enabled, mine) {
  if (!enabled || p.machine) return []
  const action = actionOf(p, mine)
  const stopped = action ? action.name === 'start' : stateOf(p) === 'stopped'
  return (stopped ? ['start'] : ['stop', 'restart']).map((name) => ({ name, disabled: !!action }))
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
