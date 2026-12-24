<!-- Portrait-friendly slide viewer: swipe, arrow keys, or tap the left/right third.
     A deck is rendered to HTML once (cached per deck object); the previous, current and next slide
     stay mounted (only the current is visible), so their images are already loaded and a slide
     change is a visibility toggle: no Markdown, no requests. -->
<script setup>
import { computed, watchEffect } from 'vue'
import { md } from '../md.js'
import { fp, go, hp, loadDeck, store } from '../store.js'
import SwipeCard from './SwipeCard.vue'

const props = defineProps({ deck: String, n: Number })
watchEffect(() => loadDeck(props.deck))
const d = computed(() => store.decks[props.deck])

const rendered = new WeakMap()   // deck payload -> [html per slide]; a live update brings a new payload
const htmls = computed(() => {
  const deck = d.value
  if (!deck) return []
  let out = rendered.get(deck)
  if (!out) {
    const base = fp('slides/') + encodeURIComponent(props.deck) + '/'
    out = deck.slides.map((s) => md(s, base))
    rendered.set(deck, out)
  }
  return out
})
const k = computed(() => (d.value ? Math.min(Math.max(1, props.n || 1), d.value.slides.length) : 1))
const window3 = computed(() => [k.value - 1, k.value, k.value + 1].filter((i) => i >= 1 && i <= htmls.value.length))
const base = computed(() => hp('slides/') + encodeURIComponent(props.deck) + '/')
const nb = computed(() => {
  const len = htmls.value.length
  return { prev: k.value > 1 ? base.value + (k.value - 1) : '', next: k.value < len ? base.value + (k.value + 1) : '', pos: `${k.value} / ${len}` }
})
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
    <SwipeCard :step="k" :prev="nb.prev" :next="nb.next" :pos="nb.pos" :up="hp('slides')" cls="slide" @tap="tap">
      <div v-for="i in window3" v-show="i === k" :key="i" class="md" v-html="htmls[i - 1]" />
    </SwipeCard>
    <div class="deckname">{{ d.title }}</div>
  </template>
</template>
