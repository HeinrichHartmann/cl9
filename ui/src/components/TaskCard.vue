<!-- One task as a swipeable card. Everything but the comments is in the task list and renders at once;
     comments fill in afterwards, cached and prefetched for the neighbours. -->
<script setup>
import { computed, watchEffect } from 'vue'
import { md } from '../md.js'
import { ago, commentCount, loadComments, prefetch, store, fp, hp } from '../store.js'
import { order } from './tasks.js'
import SwipeCard from './SwipeCard.vue'

const props = defineProps({ id: String })
const issues = computed(() => store.tasks?.issues || [])
const i = computed(() => issues.value.find((x) => x.id === props.id) || { id: props.id, title: store.tasks ? 'No such task' : 'loading…' })
const comments = computed(() => store.comments[props.id])
const needsComments = computed(() => commentCount(props.id) > 0)
const deps = computed(() => {
  const ids = (i.value.dependencies || []).map((d) => d.depends_on_id)
  return [['Depends on', ids.map((id) => issues.value.find((x) => x.id === id) || { id, title: '' })],
    ['Blocks', issues.value.filter((x) => (x.dependencies || []).some((d) => d.depends_on_id === props.id))]].filter((s) => s[1].length)
})
const nb = computed(() => {
  const list = order.value, k = list.indexOf(props.id), h = (x) => (x ? hp('tasks/') + encodeURIComponent(x) : '')
  return { prev: h(list[k - 1]), next: h(list[k + 1]), pos: k >= 0 ? `${k + 1} / ${list.length}` : '' }
})
watchEffect(() => {
  if (!store.tasks) return
  if (needsComments.value && !comments.value) loadComments(props.id)
  prefetch(order.value, props.id)
})
const sections = computed(() => [['Description', i.value.description], ['Design', i.value.design], ['Acceptance', i.value.acceptance_criteria], ['Notes', i.value.notes]].filter((s) => s[1]))
</script>

<template>
  <SwipeCard :key="id" :prev="nb.prev" :next="nb.next" :pos="nb.pos" :up="hp('tasks')">
    <div class="meta"><span class="st" :class="'st-' + i.status">{{ i.status }}</span><span class="prio">P{{ i.priority }}</span><span>{{ i.issue_type }}</span><span class="id">{{ i.id }}</span></div>
    <h2>{{ i.title }}</h2>
    <div class="meta">
      <span v-for="l in i.labels || []" :key="l" class="lbl">{{ l }}</span>
      <span v-if="i.assignee">@{{ i.assignee }}</span><span v-if="i.updated_at">updated {{ ago(i.updated_at) }} ago</span>
    </div>
    <template v-for="[name, v] in sections" :key="name"><h4>{{ name }}</h4><div class="md" v-html="md(v)" /></template>
    <template v-if="i.close_reason"><h4>Closed</h4><p>{{ i.close_reason }}</p></template>
    <template v-for="[name, xs] in deps" :key="name">
      <h4>{{ name }}</h4>
      <a v-for="d in xs" :key="d.id" class="dep" :class="'st-' + d.status" :href="hp('tasks/') + encodeURIComponent(d.id)">{{ d.id }} · {{ d.title }}</a>
    </template>
    <template v-if="needsComments && !(i.comments_unknown && !comments?.error && !comments?.length)">
      <h4>Comments</h4>
      <div v-if="!comments" class="loading">loading comments…</div>
      <div v-else-if="comments.error" class="loading">Could not load the comments: {{ comments.error }}</div>
      <div v-for="c in comments" v-else :key="c.id" class="cmt"><b>{{ c.author }}</b> <span class="ago">{{ ago(c.created_at) }}</span><div class="md" v-html="md(c.text || '')" /></div>
    </template>
  </SwipeCard>
</template>
