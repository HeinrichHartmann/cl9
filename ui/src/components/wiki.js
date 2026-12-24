import { computed } from 'vue'
import { store, ui } from '../store.js'

export const shown = computed(() => {
  const needle = ui.q.wiki.trim().toLowerCase()
  return (store.wiki || []).filter((p) => !needle || (p.title + ' ' + p.slug + ' ' + p.tags.join(' ') + ' ' + p.markdown).toLowerCase().includes(needle))
})
export const order = computed(() => shown.value.map((p) => p.slug))
