// One reactive store for the whole app: the project's tasks, wiki and slides, kept current by the
// server's Server-Sent Events (/api/events). Views render synchronously from here, so swipes never
// wait on the network; only task comments are fetched per task, cached and prefetched.
import { reactive, ref } from 'vue'
import { createLink } from './link.js'

const TIMEOUT = 60000   // a request of a sleeping phone may otherwise never end, and hold up what waits for it
const raw = async (p) => {
  const stop = new AbortController()
  const timer = setTimeout(() => stop.abort(), TIMEOUT)
  try {
    const r = await fetch('/api/' + p, { cache: 'no-store', signal: stop.signal })
    const j = await r.json()
    heard()
    if (!r.ok) throw new Error(j.error || r.status)
    return j
  } finally { clearTimeout(timer) }
}
// Project-scoped API: /api/p/<uuid>/... in global mode, /api/... for `cl9 ui` in one project.
const prefix = () => (mode.value === 'global' ? 'p/' + encodeURIComponent(route.value.pid) + '/' : '')
export const api = (p) => raw(prefix() + p)

export const mode = ref('')   // single | global
export const store = reactive({
  project: '',
  projects: [],           // global mode: [{ uuid, short, name, open, tasks_provider, master }]
  tasks: null,            // { state, hint, issues }
  wiki: null,             // [{ slug, rel, title, markdown, backlinks, ... }]
  slides: null,           // [{ deck, title, date }]
  decks: {},              // deck -> { slides: [...] }
  comments: {},           // task id -> [comment], or { error }
  live: false,            // event stream connected
  since: Date.now(),      // connected, or offline, since then
  heard: null,            // when the server last answered or sent anything
  reloads: 0,             // bumps with the refresh button, for what fetches itself
  stale: null,            // a project on another machine that is not up to date: { machine, problem, seen }
})

function heard() { store.heard = Date.now() }

// UI state that should survive navigation (filters, folded columns, card order).
export const ui = reactive({ q: { tasks: '', wiki: '' }, fold: { closed: true }, order: { tasks: [], wiki: [] } })

// ---- hash routing (no page loads) -------------------------------------------------------------
export const route = ref(parse())
function parse() {
  let parts = location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent)
  let pid = ''
  if (parts[0] === 'p' && parts[1]) { pid = parts[1]; parts = parts.slice(2) }
  const top = ['tasks', 'wiki', 'slides', 'cron', 'projects'].includes(parts[0]) ? parts[0] : 'tasks'
  return { pid, top, parts: parts.slice(1).filter(Boolean) }
}
window.addEventListener('hashchange', () => {
  const r = parse()
  if (mode.value === 'global' && r.pid !== route.value.pid) switchProject(r.pid)
  route.value = r
  window.scrollTo(0, 0)
})
export const go = (hash) => { location.hash = hash }
// Hash and file URLs inside the current project.
export const scheduleNow = () => raw('cron')   // global mode only: not about one project
export const hp = (path) => (mode.value === 'global' ? '#/p/' + encodeURIComponent(route.value.pid) + '/' : '#/') + path
export const fp = (path) => (mode.value === 'global' ? '/p/' + encodeURIComponent(route.value.pid) : '') + '/files/' + path

// ---- loading ----------------------------------------------------------------------------------
let pending = {}
let gen = 0   // bumps on project switch; late answers for the previous project are dropped
const newest = {}   // kind -> number of the last request or event: an older answer does not replace it
export function load(kind) {
  if (store[kind] || pending[kind]) return pending[kind]
  return fetchKind(kind)
}
function fetchKind(kind) {
  const g = gen, n = (newest[kind] = (newest[kind] || 0) + 1)
  const current = () => g === gen && n === newest[kind]
  return (pending[kind] = api(kind).then((d) => { if (current()) store[kind] = d }).catch((e) => {
    // a list already shown stays: the top bar says how old it is
    if (kind === 'tasks' && current() && store.tasks?.state !== 'ok') store.tasks = { state: 'error', hint: String(e.message || e), issues: [] }
  }).finally(() => { if (current()) pending[kind] = null }))
}
export function loadDeck(deck) {
  if (store.decks[deck] || pending['deck:' + deck]) return
  const g = gen
  pending['deck:' + deck] = api('slides/' + encodeURIComponent(deck))
    .catch(() => ({ deck, title: deck, slides: ['This deck could not be loaded.'] }))
    .then((d) => { if (g === gen) { store.decks[deck] = d; delete pending['deck:' + deck] } })
}
// After every (re)connect: events may have been missed (phone asleep, server restarted), so refetch what is shown.
function refresh() {
  for (const kind of ['tasks', 'wiki', 'slides']) if (store[kind] || pending[kind] || kind === route.value.top) fetchKind(kind)   // the schedule fetches itself
  store.comments = {}
  for (const deck of Object.keys(store.decks)) {
    const g = gen
    api('slides/' + encodeURIComponent(deck)).then((d) => { if (g === gen) store.decks[deck] = d }).catch(() => { if (g === gen) delete store.decks[deck] })
  }
}

const inflight = {}
let chain = Promise.resolve()   // one bd call at a time: the server serializes bd anyway
export function loadComments(id) {
  if (store.comments[id] || inflight[id]) return inflight[id]
  const g = gen
  const p = chain.then(() => api('tasks/' + encodeURIComponent(id))).catch((e) => ({ error: String(e.message || e) })).then((d) => { if (g === gen) store.comments[id] = d }).finally(() => { delete inflight[id] })
  chain = p
  return (inflight[id] = p)
}
export const commentCount = (id) => {   // Todoist does not say: 1, so they are loaded
  const i = (store.tasks?.issues || []).find((x) => x.id === id)
  return i?.comments_unknown ? 1 : i?.comment_count || 0
}
export function prefetch(list, cur) {   // next, next+1, prev
  const i = list.indexOf(cur)
  for (const id of [list[i + 1], list[i + 2], list[i - 1]]) if (id && commentCount(id)) loadComments(id)
}

// ---- the agent's stop, start and restart (ADR 0033); global mode only --------------------------
export const actions = reactive({ known: false, enabled: false, unlocked: false, digits: 0 })
export const loadActions = async () => {
  try { Object.assign(actions, await raw('actions'), { known: true }) } catch { /* the top bar says that we are offline */ }
}
// The header is what a page of another site cannot send.
async function post(path, body) {
  try {
    const r = await fetch('/api/' + path, { method: 'POST', cache: 'no-store', signal: AbortSignal.timeout(TIMEOUT),
      headers: { 'content-type': 'application/json', 'x-cl9-action': '1' }, body: JSON.stringify(body || {}) })
    const j = await r.json()
    return r.ok ? '' : j.error || String(r.status)
  } catch (e) { return String(e.message || e) }
}
// Both answer with why not, empty when it went well.
export async function unlock(pin) {
  const why = await post('unlock', { pin })
  if (!why) actions.unlocked = true
  return why
}
export async function act(uuid, name) {
  const why = await post('p/' + encodeURIComponent(uuid) + '/agent/' + name)
  if (why === 'locked') actions.unlocked = false
  await refreshProjects()
  return why
}

// ---- live updates -----------------------------------------------------------------------------
const pushed = (kind) => { newest[kind] = (newest[kind] || 0) + 1; pending[kind] = null }
const link = createLink({
  open: () => new EventSource('/api/' + prefix() + 'events'),
  onStatus: (live, at) => { store.live = live; store.since = at },
  onUp: () => refreshAll(),
  events: {
    ping: () => heard(),
    agent: () => { heard(); refreshProjects() },   // an action began or ended, also on another project
    // Only for a project on another machine: whether what is shown is what is there now.
    state: (e) => {
      heard()
      const ev = JSON.parse(e.data)
      const was = store.stale
      store.stale = ev.current ? null : ev
      if (ev.current && was) refresh()   // comments and decks were not sent: ask again
    },
    tasks: (e) => {
      heard()
      pushed('tasks')
      store.tasks = JSON.parse(e.data).data
      store.comments = {}   // may be stale; the open card refetches its own
    },
    wiki: (e) => { heard(); pushed('wiki'); store.wiki = JSON.parse(e.data).pages },
    slides: (e) => {
      heard()
      pushed('slides')
      const ev = JSON.parse(e.data)
      store.slides = ev.decks
      for (const d of ev.removed) delete store.decks[d]
      Object.assign(store.decks, ev.data)
    },
  },
})
// What is shown, the project list included (it has no events).
function refreshAll() {
  refresh()
  refreshProjects()
}
// The refresh button: a new stream, and everything asked again even if that does not open.
export function reload() {
  if (!ready.value) return connect()
  store.reloads++
  link.restart()
  refreshAll()
}
setInterval(() => (ready.value ? link.check() : connect()), 5000)
function wake() {
  if (document.visibilityState !== 'visible' || !ready.value) return
  if (!link.wake()) refreshAll()
}
document.addEventListener('visibilitychange', wake)
window.addEventListener('pageshow', (e) => { if (e.persisted) wake() })
window.addEventListener('online', wake)
window.addEventListener('offline', () => link.down())

function switchProject(pid) {
  gen++
  pending = {}
  Object.assign(store, { tasks: null, wiki: null, slides: null, decks: {}, comments: {}, stale: null })
  ui.q.tasks = ''; ui.q.wiki = ''
  const p = store.projects.find((x) => x.uuid === pid)
  store.project = p ? p.name : pid
  document.title = 'cl9 · ' + store.project
  localStorage.setItem('cl9.project', pid)
  route.value = { ...route.value, pid }
  link.restart()
}

export const ready = ref(false)
let connecting = null
export function connect() {   // tried again until it works: the page may be opened while the server is away
  if (ready.value) return
  return (connecting ||= start().catch(() => {}).finally(() => { connecting = null }))
}
async function start() {
  const p = await raw('project')
  mode.value = p.mode
  if (p.mode === 'single') {
    store.project = p.name
    document.title = 'cl9 · ' + p.name
    link.restart()
  } else {
    store.projects = await raw('projects')
    const ids = store.projects.map((x) => x.uuid)
    let pid = route.value.pid
    if (!ids.includes(pid)) pid = ids.includes(localStorage.getItem('cl9.project')) ? localStorage.getItem('cl9.project') : ids[0] || ''
    switchProject(pid)
    if (route.value.pid !== parse().pid) history.replaceState(null, '', hp(route.value.top))
  }
  ready.value = true
}
let asked = 0, applied = 0   // of the project list: a slow older answer does not replace a newer one
export const refreshProjects = async () => {
  if (mode.value !== 'global') return
  const n = ++asked
  try {
    const list = await raw('projects')
    if (n > applied) { applied = n; store.projects = list }
  } catch { /* the list stays; the top bar says that we are offline */ }
}

export const ago = (s) => {
  if (!s) return ''
  const d = (Date.now() - Date.parse(s)) / 1000
  return d < 3600 ? Math.max(1, Math.round(d / 60)) + 'm' : d < 86400 ? Math.round(d / 3600) + 'h' : Math.round(d / 86400) + 'd'
}
