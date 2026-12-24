// cl9 ui (spike): hash-routed single page app, plain JS, no build step.
// Tasks board logic (columns, blocked/ready, sorting) follows Agent Canvas widget/issues.vue;
// wiki list/page follows widget/wiki.vue. Detail views are swipeable cards on touch screens.
const $view = document.getElementById('view')
const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
const api = async (p) => { const r = await fetch('/api/' + p, { cache: 'no-store' }); const j = await r.json(); if (!r.ok) throw new Error(j.error || r.status); return j }
const state = { q: { tasks: '', wiki: '' }, fold: { closed: true }, order: { tasks: [], wiki: [] } }

fetch('/api/project').then((r) => r.json()).then((p) => { document.getElementById('proj').textContent = p.name; document.title = 'cl9 · ' + p.name })
document.getElementById('logo').onclick = () => { location.hash = '#/tasks' }

// ---- swipe ------------------------------------------------------------------------------------
let swipe = null   // { prev, next } hashes for the current card
let t0 = null
let swipeDir = null   // entry animation for the card a swipe opens
document.addEventListener('touchstart', (e) => { if (swipe && e.touches.length === 1) t0 = { x: e.touches[0].clientX, y: e.touches[0].clientY } }, { passive: true })
document.addEventListener('touchmove', (e) => {
  if (!t0 || !swipe) return
  const dx = e.touches[0].clientX - t0.x, dy = e.touches[0].clientY - t0.y
  const card = document.querySelector('.card')
  if (card && Math.abs(dx) > Math.abs(dy)) card.style.transform = `translateX(${dx * 0.6}px) rotate(${dx / 60}deg)`
}, { passive: true })
document.addEventListener('touchend', (e) => {
  if (!t0 || !swipe) return
  const dx = e.changedTouches[0].clientX - t0.x, dy = e.changedTouches[0].clientY - t0.y
  t0 = null
  const card = document.querySelector('.card')
  if (Math.abs(dx) > 70 && Math.abs(dx) > 1.5 * Math.abs(dy)) {
    const to = dx < 0 ? swipe.next : swipe.prev
    if (to) { swipeDir = dx < 0 ? 'in-right' : 'in-left'; location.hash = to; return }
  }
  if (card) card.style.transform = ''
})
document.addEventListener('keydown', (e) => {
  if (!swipe || e.target.tagName === 'INPUT') return
  if (e.key === 'ArrowRight' && swipe.next) location.hash = swipe.next
  if (e.key === 'ArrowLeft' && swipe.prev) location.hash = swipe.prev
  if (e.key === 'Escape' && swipe.up) location.hash = swipe.up
})
function neighbours(list, cur, prefix, up) {
  const i = list.indexOf(cur)
  return { prev: i > 0 ? prefix + encodeURI(list[i - 1]) : null, next: i >= 0 && i < list.length - 1 ? prefix + encodeURI(list[i + 1]) : null, up, pos: i >= 0 ? `${i + 1} / ${list.length}` : '' }
}
function cardNav(nb) {
  return `<div class="cardnav"><a class="btn" href="${nb.up}">‹ Back</a><span class="pos">${nb.pos}</span>
    <span>${nb.prev ? `<a class="btn" href="${nb.prev}">←</a>` : '<span class="btn off">←</span>'}
    ${nb.next ? `<a class="btn" href="${nb.next}">→</a>` : '<span class="btn off">→</span>'}</span></div>`
}

// ---- data cache -------------------------------------------------------------------------------
// Lists are fetched once per session (list views refresh in the background). Cards render
// synchronously from memory; only task extras (deps, comments) come from `bd show`, cached per
// id and prefetched for the neighbours, so a swipe never waits on the network.
const cache = { tasks: null, detail: new Map(), wiki: null, decks: new Map() }
const getTasks = (fresh) => { if (fresh || !cache.tasks) { const p = api('tasks'); p.catch(() => {}); if (!cache.tasks || fresh === 'now') cache.tasks = p; return p } return cache.tasks }
const getWiki = () => (cache.wiki ||= api('wiki'))
const getDeck = (d) => { if (!cache.decks.has(d)) cache.decks.set(d, api('slides/' + encodeURIComponent(d))); return cache.decks.get(d) }
function getDetail(id) {
  if (!cache.detail.has(id)) { const p = api('tasks/' + encodeURIComponent(id)); p.catch(() => cache.detail.delete(id)); cache.detail.set(id, p) }
  return cache.detail.get(id)
}
function prefetch(list, cur) {   // next, next+1, prev: one at a time (bd is serialized anyway)
  const i = list.indexOf(cur)
  const ids = [list[i + 1], list[i + 2], list[i - 1]].filter((x) => x && !cache.detail.has(x))
  ids.reduce((p, id) => p.then(() => getDetail(id)).catch(() => {}), Promise.resolve())
}

// ---- tasks ------------------------------------------------------------------------------------
const COLS = [{ key: 'blocked', name: 'Blocked' }, { key: 'open', name: 'Ready' }, { key: 'in_progress', name: 'In progress' }, { key: 'closed', name: 'Closed' }]
const isBlocked = (i) => i.status === 'blocked' || (i.status === 'open' && i.ready === false && (i.dependency_count || 0) > 0)
const colOf = (i) => (i.status === 'closed' ? 'closed' : isBlocked(i) ? 'blocked' : i.status === 'deferred' ? 'open' : i.status)
const byPrio = (a, b) => a.priority - b.priority || (b.updated_at || '').localeCompare(a.updated_at || '')
const ago = (s) => { if (!s) return ''; const d = (Date.now() - Date.parse(s)) / 1000; return d < 3600 ? Math.max(1, Math.round(d / 60)) + 'm' : d < 86400 ? Math.round(d / 3600) + 'h' : Math.round(d / 86400) + 'd' }

function taskOrder(j) {
  const needle = state.q.tasks.trim().toLowerCase()
  const shown = j.issues.filter((i) => !needle || (i.id + ' ' + i.title + ' ' + (i.labels || []).join(' ') + ' ' + (i.assignee || '')).toLowerCase().includes(needle))
  const cols = COLS.map((c) => {
    let items = shown.filter((i) => colOf(i) === c.key)
    items = c.key === 'closed' ? items.sort((a, b) => (b.closed_at || b.updated_at || '').localeCompare(a.closed_at || a.updated_at || '')).slice(0, 40) : items.sort(byPrio)
    return { ...c, items }
  })
  state.order.tasks = cols.flatMap((c) => (state.fold[c.key] ? [] : c.items.map((i) => i.id)))
  return cols
}

async function viewTasks() {
  const render = (j) => {
    if (!location.hash.match(/^#?\/?(tasks)?\/?$/)) return
    if (j.state !== 'ok') { $view.innerHTML = `<div class="empty"><h2>No tasks</h2><p>${esc(j.hint)}</p></div>`; return }
    const draw = () => {
      const cols = taskOrder(j)
      document.getElementById('cols').innerHTML = cols.map((c) => `
        <section class="col col-${c.key}">
          <h3 data-fold="${c.key}">${state.fold[c.key] ? '▸' : '▾'} ${c.name} <span class="n">${c.items.length}</span></h3>
          ${state.fold[c.key] ? '' : c.items.map((i) => `
            <a class="issue p${i.priority}" href="#/tasks/${encodeURIComponent(i.id)}">
              <div class="t">${esc(i.title)}</div>
              <div class="meta"><span class="prio">P${i.priority}</span><span>${esc(i.issue_type)}</span><span class="id">${esc(i.id)}</span>
                ${(i.labels || []).map((l) => `<span class="lbl">${esc(l)}</span>`).join('')}
                ${i.comment_count ? `<span>💬${i.comment_count}</span>` : ''}<span class="ago">${ago(i.updated_at)}</span></div>
            </a>`).join('') || '<div class="none">—</div>'}
        </section>`).join('')
      document.querySelectorAll('[data-fold]').forEach((h) => { h.onclick = () => { state.fold[h.dataset.fold] = !state.fold[h.dataset.fold]; draw() } })
    }
    $view.innerHTML = `<div class="bar"><input id="q" type="search" placeholder="Filter tasks" value="${esc(state.q.tasks)}"></div><div id="cols" class="cols"></div>`
    document.getElementById('q').oninput = (e) => { state.q.tasks = e.target.value; draw() }
    draw()
  }
  const had = cache.tasks
  render(await getTasks())
  if (had) getTasks('now').then((j) => { cache.detail.clear(); render(j) })   // background refresh
}

const sec = (name, v) => (v ? `<h4>${name}</h4><div class="md">${md(v)}</div>` : '')
const deps = (name, xs) => (xs && xs.length ? `<h4>${name}</h4>${xs.map((d) => `<a class="dep st-${esc(d.status)}" href="#/tasks/${encodeURIComponent(d.id)}">${esc(d.id)} · ${esc(d.title)}</a>`).join('')}` : '')
const extras = (d) => deps('Depends on', d.dependencies) + deps('Blocks', d.dependents) +
  ((d.comments || []).length ? '<h4>Comments</h4>' + d.comments.map((c) => `<div class="cmt"><b>${esc(c.author)}</b> <span class="ago">${ago(c.created_at)}</span><div class="md">${md(c.text || '')}</div></div>`).join('') : '')

async function viewTask(id) {
  const j = await getTasks()
  if (!state.order.tasks.length && j.issues) taskOrder(j)
  const i = (j.issues || []).find((x) => x.id === id) || { id, title: id, status: '', priority: '', issue_type: '' }
  const nb = neighbours(state.order.tasks, id, '#/tasks/', '#/tasks'); swipe = nb
  const needsExtra = (i.dependency_count || 0) + (i.dependent_count || 0) + (i.comment_count || 0) > 0 || !i.title
  $view.innerHTML = cardNav(nb) + `<article class="card">
    <div class="meta"><span class="st st-${esc(i.status)}">${esc(i.status)}</span><span class="prio">P${i.priority}</span><span>${esc(i.issue_type)}</span><span class="id">${esc(i.id)}</span></div>
    <h2>${esc(i.title)}</h2>
    <div class="meta">${(i.labels || []).map((l) => `<span class="lbl">${esc(l)}</span>`).join('')}${i.assignee ? `<span>@${esc(i.assignee)}</span>` : ''}<span>updated ${ago(i.updated_at)} ago</span></div>
    ${sec('Description', i.description)}${sec('Design', i.design)}${sec('Acceptance', i.acceptance_criteria)}${sec('Notes', i.notes)}
    ${i.close_reason ? `<h4>Closed</h4><p>${esc(i.close_reason)}</p>` : ''}
    <div id="extra">${needsExtra ? '<div class="loading">loading details…</div>' : ''}</div>
  </article>`
  prefetch(state.order.tasks, id)
  if (!needsExtra) return
  const fill = (d) => { const el = document.getElementById('extra'); if (el && swipe === nb) el.innerHTML = extras(d) }
  getDetail(id).then(fill, () => fill({}))
}

// ---- wiki -------------------------------------------------------------------------------------
async function viewWiki() {
  const pages = await getWiki()
  if (!pages.length) { $view.innerHTML = '<div class="empty"><h2>No wiki</h2><p>This project has no <code>wiki/</code> pages yet.</p></div>'; return }
  const draw = () => {
    const needle = state.q.wiki.trim().toLowerCase()
    const shown = pages.filter((p) => !needle || (p.title + ' ' + p.slug + ' ' + p.tags.join(' ') + ' ' + p.markdown).toLowerCase().includes(needle))
    state.order.wiki = shown.map((p) => p.slug)
    document.getElementById('pages').innerHTML = shown.map((p) => `
      <a class="page" href="#/wiki/${encodeURI(p.slug)}"><div class="t">${esc(p.title)}</div>
      <div class="meta">${p.type ? `<span class="lbl">${esc(p.type)}</span>` : ''}<span class="id">${esc(p.rel)}</span>${p.tags.map((t) => `<span>#${esc(t)}</span>`).join('')}<span class="ago">${esc(p.updated)}</span></div></a>`).join('')
  }
  $view.innerHTML = `<div class="bar"><input id="q" type="search" placeholder="Filter pages" value="${esc(state.q.wiki)}"></div><div id="pages" class="list"></div>`
  document.getElementById('q').oninput = (e) => { state.q.wiki = e.target.value; draw() }
  draw()
}

async function viewPage(slug) {
  const pages = await getWiki()
  if (!state.order.wiki.length) state.order.wiki = pages.map((p) => p.slug)
  const p = pages.find((x) => x.slug.toLowerCase() === slug.toLowerCase()) || pages.find((x) => x.slug.split('/').pop().toLowerCase() === slug.toLowerCase())
  if (!p) throw new Error('No such page: ' + slug)
  const nb = neighbours(state.order.wiki, p.slug, '#/wiki/', '#/wiki'); swipe = nb
  const base = '/files/wiki/' + (p.rel.includes('/') ? p.rel.replace(/[^/]+$/, '') : '')
  $view.innerHTML = cardNav(nb) + `<article class="card wiki">
    <div class="meta">${p.type ? `<span class="lbl">${esc(p.type)}</span>` : ''}<span class="id">${esc(p.rel)}</span>${p.updated ? `<span>updated ${esc(p.updated)}</span>` : ''}${p.tags.map((t) => `<span>#${esc(t)}</span>`).join('')}</div>
    <div class="md">${p.html ||= md(p.markdown, base)}</div>
    ${p.backlinks.length ? '<h4>Linked from</h4>' + p.backlinks.map((b) => `<a class="dep" href="#/wiki/${encodeURI(b.slug)}">${esc(b.title)}</a>`).join('') : ''}
  </article>`
}

// ---- slides -----------------------------------------------------------------------------------
async function viewSlides() {
  const decks = await (cache.deckList ||= api('slides'))
  if (!decks.length) {
    $view.innerHTML = `<div class="empty"><h2>No slides yet</h2><p>Decks live in <code>slides/&lt;yyyy-mm-dd-name&gt;/slides.md</code>
      (Slidev Markdown: frontmatter with <code>title</code> and <code>date</code>, slides separated by <code>---</code>).</p></div>`
    return
  }
  $view.innerHTML = '<div class="list">' + decks.map((d) => `<a class="page" href="#/slides/${encodeURIComponent(d.deck)}/1"><div class="t">${esc(d.title)}</div><div class="meta"><span>${esc(d.date)}</span><span class="id">${esc(d.deck)}</span></div></a>`).join('') + '</div>'
}

async function viewDeck(deck, n) {
  const d = await getDeck(deck)
  const k = Math.min(Math.max(1, n || 1), d.slides.length)
  const ids = d.slides.map((_, i) => String(i + 1))
  const nb = neighbours(ids, String(k), `#/slides/${encodeURIComponent(deck)}/`, '#/slides'); swipe = nb
  $view.innerHTML = cardNav(nb) + `<article class="card slide"><div class="md">${md(d.slides[k - 1] || '', '/files/slides/' + encodeURIComponent(deck) + '/')}</div></article>
    <div class="deckname">${esc(d.title)}</div>`
  // Tap left/right third of the slide also moves (presentation habit).
  document.querySelector('.slide').onclick = (e) => {
    if (e.target.closest('a')) return
    const x = e.clientX / window.innerWidth
    if (x > 0.66 && nb.next) location.hash = nb.next
    else if (x < 0.33 && nb.prev) location.hash = nb.prev
  }
}

// ---- router -----------------------------------------------------------------------------------
async function route() {
  const parts = location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent)
  const top = ['tasks', 'wiki', 'slides'].includes(parts[0]) ? parts[0] : 'tasks'
  document.querySelectorAll('[data-nav]').forEach((a) => a.classList.toggle('on', a.dataset.nav === top))
  swipe = null
  try {
    if (top === 'tasks') parts[1] ? await viewTask(parts[1]) : await viewTasks()
    else if (top === 'wiki') parts[1] ? await viewPage(parts.slice(1).join('/')) : await viewWiki()
    else parts[1] ? await viewDeck(parts[1], parseInt(parts[2], 10)) : await viewSlides()
  } catch (e) { $view.innerHTML = `<div class="empty"><h2>Error</h2><p>${esc(e.message || e)}</p></div>` }
  window.scrollTo(0, 0)
  const c = document.querySelector('.card'); if (c && swipeDir) c.classList.add(swipeDir)
  swipeDir = null
}
window.addEventListener('hashchange', route)
route()
