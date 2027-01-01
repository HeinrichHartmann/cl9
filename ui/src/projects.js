// The projects by what their agent does, and what can be done about it (ADR 0033). The states are the status hook's.
export const STATES = ['blocked', 'working', 'idle', 'stopped']
// stopped: no agent process, never started included
export const stateOf = (p) => (STATES.includes(p.master) ? p.master : 'stopped')
export const busy = (p) => ['blocked', 'working'].includes(stateOf(p))
// The non-empty groups, in the order of STATES; within one, the order of the list.
export const grouped = (projects) => STATES.map((state) => ({ state, projects: projects.filter((p) => stateOf(p) === state) })).filter((g) => g.projects.length)
// For the dropdown: the same order, the stopped ones last.
export const ordered = (projects) => grouped(projects).flatMap((g) => g.projects)

// The buttons of a row. An agent on another machine is left to the command line.
export function buttons(p, enabled) {
  if (!enabled || p.machine) return []
  if (p.action) return p.action.waiting ? ['cancel'] : []
  return stateOf(p) === 'stopped' ? ['start'] : ['stop', 'restart']
}
const DOING = { start: 'starting', stop: 'stopping', restart: 'restarting' }
export function pending(p) {
  if (!p.action) return ''
  return DOING[p.action.name] + (p.action.waiting && busy(p) ? ' after this turn' : '…')
}
// The question before a button's action; empty for one that needs none.
export function question(p, name) {
  if (!['stop', 'restart'].includes(name) || !busy(p)) return ''
  return `${p.name} is ${stateOf(p)}. ${name === 'stop' ? 'Stop' : 'Restart'} it after this turn?`
}
