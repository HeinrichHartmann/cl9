<!-- Portrait-friendly slide viewer: swipe, arrow keys, or tap the left/right third. -->
<script setup>
import { computed, watchEffect } from 'vue'
import { md } from '../md.js'
import { go, loadDeck, store } from '../store.js'
import SwipeCard from './SwipeCard.vue'

const props = defineProps({ deck: String, n: Number })
watchEffect(() => loadDeck(props.deck))
const d = computed(() => store.decks[props.deck])
const k = computed(() => (d.value ? Math.min(Math.max(1, props.n || 1), d.value.slides.length) : 1))
const base = computed(() => '#/slides/' + encodeURIComponent(props.deck) + '/')
const nb = computed(() => {
  const len = d.value?.slides.length || 0
  return { prev: k.value > 1 ? base.value + (k.value - 1) : '', next: k.value < len ? base.value + (k.value + 1) : '', pos: `${k.value} / ${len}` }
})
const html = computed(() => (d.value ? md(d.value.slides[k.value - 1] || '', '/files/slides/' + encodeURIComponent(props.deck) + '/') : ''))
function tap(e) {
  if (e.target.closest('a')) return
  const x = e.clientX / window.innerWidth
  if (x > 0.66 && nb.value.next) { window.__cl9SwipeDir = 'in-right'; go(nb.value.next) }
  else if (x < 0.33 && nb.value.prev) { window.__cl9SwipeDir = 'in-left'; go(nb.value.prev) }
}
</script>

<template>
  <div v-if="!d" class="empty"><p class="loading">loading deck…</p></div>
  <template v-else>
    <SwipeCard :key="k" :prev="nb.prev" :next="nb.next" :pos="nb.pos" up="#/slides" cls="slide" @tap="tap">
      <div class="md" v-html="html" />
    </SwipeCard>
    <div class="deckname">{{ d.title }}</div>
  </template>
</template>
