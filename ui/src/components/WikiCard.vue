<!-- One wiki page as a swipeable card; all pages are in memory, so swipes make no requests. -->
<script setup>
import { computed } from 'vue'
import { md } from '../md.js'
import { store, fp, hp } from '../store.js'
import { order } from './wiki.js'
import SwipeCard from './SwipeCard.vue'

const props = defineProps({ slug: String })
const page = computed(() => {
  const s = props.slug.toLowerCase(), pages = store.wiki || []
  return pages.find((x) => x.slug.toLowerCase() === s) || pages.find((x) => x.slug.split('/').pop().toLowerCase() === s)
})
const html = computed(() => {
  const p = page.value
  return p ? md(p.markdown, fp('wiki/') + (p.rel.includes('/') ? p.rel.replace(/[^/]+$/, '') : '')).replaceAll('href="#/wiki/', 'href="' + hp('wiki/')) : ''
})
const nb = computed(() => {
  const list = order.value, k = page.value ? list.indexOf(page.value.slug) : -1, h = (x) => (x ? hp('wiki/') + encodeURI(x) : '')
  return { prev: h(list[k - 1]), next: h(list[k + 1]), pos: k >= 0 ? `${k + 1} / ${list.length}` : '' }
})
</script>

<template>
  <div v-if="!store.wiki" class="empty"><p class="loading">loading wiki…</p></div>
  <div v-else-if="!page" class="empty"><h2>No such page</h2><p>{{ slug }}</p></div>
  <SwipeCard v-else :key="page.slug" :prev="nb.prev" :next="nb.next" :pos="nb.pos" :up="hp('wiki')" cls="wiki">
    <div class="meta">
      <span v-if="page.type" class="lbl">{{ page.type }}</span><span class="id">{{ page.rel }}</span>
      <span v-if="page.updated">updated {{ page.updated }}</span><span v-for="t in page.tags" :key="t">#{{ t }}</span>
    </div>
    <div class="md" v-html="html" />
    <template v-if="page.backlinks.length">
      <h4>Linked from</h4>
      <a v-for="b in page.backlinks" :key="b.slug" class="dep" :href="hp('wiki/') + encodeURI(b.slug)">{{ b.title }}</a>
    </template>
  </SwipeCard>
</template>
