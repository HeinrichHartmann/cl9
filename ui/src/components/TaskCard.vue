<!-- One task as a swipeable card. Everything the list payload has renders at once; dependencies
     and comments (bd show) fill in afterwards, cached and prefetched for the neighbours. -->
<script setup>
import { computed, watchEffect } from 'vue'
import { md } from '../md.js'
import { ago, loadDetail, prefetch, store, fp, hp } from '../store.js'
import { order } from './tasks.js'
import SwipeCard from './SwipeCard.vue'

const props = defineProps({ id: String })
const issue = computed(() => (store.tasks?.issues || []).find((x) => x.id === props.id))
const detail = computed(() => store.detail[props.id])
const i = computed(() => ({ ...(issue.value || { id: props.id, title: props.id }), ...(detail.value || {}) }))
const needsExtra = computed(() => !issue.value || (issue.value.dependency_count || 0) + (issue.value.dependent_count || 0) + (issue.value.comment_count || 0) > 0)
const nb = computed(() => {
  const list = order.value, k = list.indexOf(props.id), h = (x) => (x ? hp('tasks/') + encodeURIComponent(x) : '')
  return { prev: h(list[k - 1]), next: h(list[k + 1]), pos: k >= 0 ? `${k + 1} / ${list.length}` : '' }
})
watchEffect(() => {
  if (!store.tasks) return
  if (needsExtra.value && !detail.value) loadDetail(props.id)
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
    <div v-if="needsExtra && !detail" class="loading">loading details…</div>
    <template v-if="detail">
      <template v-for="[name, xs] in [['Depends on', detail.dependencies], ['Blocks', detail.dependents]]" :key="name">
        <template v-if="xs && xs.length">
          <h4>{{ name }}</h4>
          <a v-for="d in xs" :key="d.id" class="dep" :class="'st-' + d.status" :href="hp('tasks/') + encodeURIComponent(d.id)">{{ d.id }} · {{ d.title }}</a>
        </template>
      </template>
      <template v-if="(detail.comments || []).length">
        <h4>Comments</h4>
        <div v-for="c in detail.comments" :key="c.id" class="cmt"><b>{{ c.author }}</b> <span class="ago">{{ ago(c.created_at) }}</span><div class="md" v-html="md(c.text || '')" /></div>
      </template>
    </template>
  </SwipeCard>
</template>
