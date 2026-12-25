<!-- A card in a left/right swipeable sequence (tasks, wiki pages, slides). Horizontal swipes only:
     vertical movement scrolls the page as usual. The next card is rendered from memory at once. -->
<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { go } from '../store.js'

const props = defineProps({ prev: String, next: String, up: String, pos: String, cls: String, step: Number })
const emit = defineEmits(['tap'])
const dx = ref(0)
let t0 = null

// The direction of the last swipe decides the entry animation of the card that replaces this one.
const enter = ref(window.__cl9SwipeDir || '')
window.__cl9SwipeDir = ''
// Kept mounted across steps (slides): replay the entry animation when the step changes.
watch(() => props.step, () => {
  const dir = window.__cl9SwipeDir
  window.__cl9SwipeDir = ''
  enter.value = ''
  if (dir) requestAnimationFrame(() => { enter.value = dir })
})

function move(to, dir) { if (!to) return; window.__cl9SwipeDir = dir; go(to) }
function start(e) { if (e.touches.length === 1) t0 = { x: e.touches[0].clientX, y: e.touches[0].clientY, h: null } }
function track(e) {
  if (!t0) return
  const x = e.touches[0].clientX - t0.x, y = e.touches[0].clientY - t0.y
  if (t0.h === null && (Math.abs(x) > 8 || Math.abs(y) > 8)) t0.h = Math.abs(x) > Math.abs(y)
  if (t0.h) dx.value = x
}
function end(e) {
  if (!t0) return
  const x = e.changedTouches[0].clientX - t0.x, horiz = t0.h
  t0 = null
  dx.value = 0
  if (horiz && Math.abs(x) > 60) move(x < 0 ? props.next : props.prev, x < 0 ? 'in-right' : 'in-left')
}
function key(e) {
  if (e.target.tagName === 'INPUT') return
  if (e.key === 'ArrowRight') move(props.next, 'in-right')
  if (e.key === 'ArrowLeft') move(props.prev, 'in-left')
  if (e.key === 'Escape' && props.up) go(props.up)
}
onMounted(() => document.addEventListener('keydown', key))
onBeforeUnmount(() => document.removeEventListener('keydown', key))
</script>

<template>
  <div class="cardnav">
    <a class="btn" :href="up">‹ Back</a><span class="pos">{{ pos }}</span>
    <span>
      <a v-if="prev" class="btn" :href="prev" @click="move(prev, 'in-left')">←</a><span v-else class="btn off">←</span>
      {{ ' ' }}
      <a v-if="next" class="btn" :href="next" @click="move(next, 'in-right')">→</a><span v-else class="btn off">→</span>
    </span>
  </div>
  <article class="card" :class="[cls, enter, { dragging: dx }]" :style="dx ? { transform: `translateX(${dx * 0.6}px) rotate(${dx / 60}deg)` } : null"
    @touchstart.passive="start" @touchmove.passive="track" @touchend="end" @click="emit('tap', $event)">
    <slot />
  </article>
</template>
