// One reactive store for the whole app: the project's tasks, wiki and slides, kept current by the
// server's Server-Sent Events (/api/events). Views render synchronously from here, so swipes never
// wait on the network; only task extras (deps, comments) come from `bd show`, cached and prefetched.
import { reactive, ref } from 'vue'

const raw = async (p) => {
  const r = await fetch('/api/' + p, { cache: 'no-store' })
  const j = await r.json()
  if (!r.ok) throw new Error(j.error || r.status)
  return j
}
// Project-scoped API: /api/p/<id>/... in global mode, /api/... for `cl9 ui` in one project.
const prefix = () => (mode.value === 'global' ? 'p/' + encodeURIComponent(route.value.pid) + '/' : '')
export const api = (p) => raw(prefix() + p)

export const mode = ref('')   // single | global
export const store = reactive({
  project: '',
  projects: [],           // global mode: [{ id, name, open, tasks_provider, master }]
  tasks: null,            // { state, hint, issues }
  wiki: null,             // [{ slug, rel, title, markdown, backlinks, ... }]
  slides: null,           // [{ deck, title, date }]
  decks: {},              // deck -> { slides: [...] }
  detail: {},             // task id -> bd show payload
  live: false,            // event stream connected
  lastEvent: null,        // { type, at } for the "updated" flash
})

// UI state that should survive navigation (filters, folded columns, card order).
export const ui = reactive({ q: { tasks: '', wiki: '' }, fold: { closed: true }, order: { tasks: [], wiki: [] } })

// ---- hash routing (no page loads) -------------------------------------------------------------
export const route = ref(parse())
function parse() {
  let parts = location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent)
  let pid = ''
  if (parts[0] === 'p' && parts[1]) { pid = parts[1]; parts = parts.slice(2) }
  const top = ['tasks', 'wiki', 'slides'].includes(parts[0]) ? parts[0] : 'tasks'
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
export const hp = (path) => (mode.value === 'global' ? '#/p/' + encodeURIComponent(route.value.pid) + '/' : '#/') + path
export const fp = (path) => (mode.value === 'global' ? '/p/' + encodeURIComponent(route.value.pid) : '') + '/files/' + path

// ---- loading ----------------------------------------------------------------------------------
let pending = {}
let gen = 0   // bumps on project switch; late answers for the previous project are dropped
export function load(kind) {
  if (store[kind] || pending[kind]) return pending[kind]
  const g = gen
  return (pending[kind] = api(kind).then((d) => { if (g === gen) store[kind] = d }).catch((e) => {
    if (kind === 'tasks' && g === gen) store.tasks = { state: 'error', hint: String(e.message || e), issues: [] }
  }).finally(() => { pending[kind] = null }))
}
export function loadDeck(deck) {
  if (store.decks[deck] || pending['deck:' + deck]) return
  const g = gen
  pending['deck:' + deck] = api('slides/' + encodeURIComponent(deck)).then((d) => { if (g === gen) store.decks[deck] = d }).catch(() => {})
}

const inflight = {}
let chain = Promise.resolve()   // one bd show at a time: the server serializes bd anyway
export function loadDetail(id) {
  if (store.detail[id] || inflight[id]) return inflight[id]
  const g = gen
  const p = chain.then(() => api('tasks/' + encodeURIComponent(id))).then((d) => { if (g === gen) store.detail[id] = d }).catch(() => {}).finally(() => { delete inflight[id] })
  chain = p
  return (inflight[id] = p)
}
export function prefetch(list, cur) {   // next, next+1, prev
  const i = list.indexOf(cur)
  for (const id of [list[i + 1], list[i + 2], list[i - 1]]) if (id) loadDetail(id)
}

// ---- live updates -----------------------------------------------------------------------------
let es = null
function subscribe() {
  if (es) es.close()
  store.live = false
  es = new EventSource('/api/' + prefix() + 'events')
  es.onopen = () => { store.live = true }
  es.onerror = () => { store.live = false }   // EventSource reconnects by itself
  const flash = (type) => { store.lastEvent = { type, at: Date.now() } }
  es.addEventListener('tasks', (e) => {
    store.tasks = JSON.parse(e.data).data
    store.detail = {}   // details may be stale; the open card refetches its extras
    flash('tasks')
  })
  es.addEventListener('wiki', (e) => { store.wiki = JSON.parse(e.data).pages; flash('wiki') })
  es.addEventListener('slides', (e) => {
    const ev = JSON.parse(e.data)
    store.slides = ev.decks
    for (const d of ev.removed) delete store.decks[d]
    Object.assign(store.decks, ev.data)
    flash('slides')
  })
}

function switchProject(pid) {
  gen++
  pending = {}
  Object.assign(store, { tasks: null, wiki: null, slides: null, decks: {}, detail: {} })
  ui.q.tasks = ''; ui.q.wiki = ''
  const p = store.projects.find((x) => String(x.id) === pid)
  store.project = p ? p.name : pid
  document.title = 'cl9 · ' + store.project
  localStorage.setItem('cl9.project', pid)
  route.value = { ...route.value, pid }
  subscribe()
}

export const ready = ref(false)
export async function connect() {
  const p = await raw('project')
  mode.value = p.mode
  if (p.mode === 'single') {
    store.project = p.name
    document.title = 'cl9 · ' + p.name
    subscribe()
  } else {
    store.projects = await raw('projects')
    const ids = store.projects.map((x) => String(x.id))
    let pid = route.value.pid
    if (!ids.includes(pid)) pid = ids.includes(localStorage.getItem('cl9.project')) ? localStorage.getItem('cl9.project') : ids[0] || ''
    switchProject(pid)
    if (route.value.pid !== parse().pid) history.replaceState(null, '', hp(route.value.top))
  }
  ready.value = true
}
export const refreshProjects = async () => { if (mode.value === 'global') store.projects = await raw('projects') }

export const ago = (s) => {
  if (!s) return ''
  const d = (Date.now() - Date.parse(s)) / 1000
  return d < 3600 ? Math.max(1, Math.round(d / 60)) + 'm' : d < 86400 ? Math.round(d / 3600) + 'h' : Math.round(d / 86400) + 'd'
}
