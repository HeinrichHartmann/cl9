// One reactive store for the whole app: the project's tasks, wiki and slides, kept current by the
// server's Server-Sent Events (/api/events). Views render synchronously from here, so swipes never
// wait on the network; only task extras (deps, comments) come from `bd show`, cached and prefetched.
import { reactive, ref } from 'vue'

export const api = async (p) => {
  const r = await fetch('/api/' + p, { cache: 'no-store' })
  const j = await r.json()
  if (!r.ok) throw new Error(j.error || r.status)
  return j
}

export const store = reactive({
  project: '',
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
  const parts = location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent)
  const top = ['tasks', 'wiki', 'slides'].includes(parts[0]) ? parts[0] : 'tasks'
  return { top, parts: parts.slice(1).filter(Boolean) }
}
window.addEventListener('hashchange', () => { route.value = parse(); window.scrollTo(0, 0) })
export const go = (hash) => { location.hash = hash }

// ---- loading ----------------------------------------------------------------------------------
const pending = {}
export function load(kind) {
  if (store[kind] || pending[kind]) return pending[kind]
  return (pending[kind] = api(kind).then((d) => { store[kind] = d }).catch((e) => {
    if (kind === 'tasks') store.tasks = { state: 'error', hint: String(e.message || e), issues: [] }
  }).finally(() => { pending[kind] = null }))
}
export function loadDeck(deck) {
  if (store.decks[deck] || pending['deck:' + deck]) return
  pending['deck:' + deck] = api('slides/' + encodeURIComponent(deck)).then((d) => { store.decks[deck] = d }).catch(() => {})
}

const inflight = {}
let chain = Promise.resolve()   // one bd show at a time: the server serializes bd anyway
export function loadDetail(id) {
  if (store.detail[id] || inflight[id]) return inflight[id]
  const p = chain.then(() => api('tasks/' + encodeURIComponent(id))).then((d) => { store.detail[id] = d }).catch(() => {}).finally(() => { delete inflight[id] })
  chain = p
  return (inflight[id] = p)
}
export function prefetch(list, cur) {   // next, next+1, prev
  const i = list.indexOf(cur)
  for (const id of [list[i + 1], list[i + 2], list[i - 1]]) if (id) loadDetail(id)
}

// ---- live updates -----------------------------------------------------------------------------
export function connect() {
  api('project').then((p) => { store.project = p.name; document.title = 'cl9 · ' + p.name })
  const es = new EventSource('/api/events')
  es.onopen = () => { store.live = true }
  es.onerror = () => { store.live = false }   // EventSource reconnects by itself
  const flash = (type) => { store.lastEvent = { type, at: Date.now() } }
  es.addEventListener('tasks', (e) => {
    const ev = JSON.parse(e.data)
    store.tasks = ev.data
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

export const ago = (s) => {
  if (!s) return ''
  const d = (Date.now() - Date.parse(s)) / 1000
  return d < 3600 ? Math.max(1, Math.round(d / 60)) + 'm' : d < 86400 ? Math.round(d / 3600) + 'h' : Math.round(d / 86400) + 'd'
}
