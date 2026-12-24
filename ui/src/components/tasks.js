// Board logic ported from Agent Canvas widget/issues.vue: columns, the "blocked" rule, sorting.
import { computed } from 'vue'
import { store, ui } from '../store.js'

export const COLS = [{ key: 'blocked', name: 'Blocked' }, { key: 'open', name: 'Ready' }, { key: 'in_progress', name: 'In progress' }, { key: 'closed', name: 'Closed' }]
export const isBlocked = (i) => i.status === 'blocked' || (i.status === 'open' && i.ready === false && (i.dependency_count || 0) > 0)
const colOf = (i) => (i.status === 'closed' ? 'closed' : isBlocked(i) ? 'blocked' : i.status === 'deferred' ? 'open' : i.status)
const byPrio = (a, b) => a.priority - b.priority || (b.updated_at || '').localeCompare(a.updated_at || '')

export const columns = computed(() => {
  const issues = store.tasks?.issues || []
  const needle = ui.q.tasks.trim().toLowerCase()
  const shown = issues.filter((i) => !needle || (i.id + ' ' + i.title + ' ' + (i.labels || []).join(' ') + ' ' + (i.assignee || '')).toLowerCase().includes(needle))
  return COLS.map((c) => {
    let items = shown.filter((i) => colOf(i) === c.key)
    items = c.key === 'closed'
      ? items.sort((a, b) => (b.closed_at || b.updated_at || '').localeCompare(a.closed_at || a.updated_at || '')).slice(0, 40)
      : items.sort(byPrio)
    return { ...c, items }
  })
})
// Swipe order: what the board shows, top to bottom, folded columns skipped.
export const order = computed(() => columns.value.flatMap((c) => (ui.fold[c.key] ? [] : c.items.map((i) => i.id))))
