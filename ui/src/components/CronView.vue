<!-- The owner's schedule, as `cl9 cron list` shows it. Read-only: the server takes nothing. -->
<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { scheduleNow, store } from '../store.js'

const data = ref(null)
const failed = ref('')
const load = () => scheduleNow().then((d) => { data.value = d; failed.value = '' }).catch((e) => { failed.value = String(e.message || e) })
const when = (s) => (s ? new Date(s).toLocaleString([], { weekday: 'short', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '')
let timer = null
watch(() => store.reloads, load)
onMounted(() => { load(); timer = setInterval(load, 10000) })
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <div v-if="!data" class="empty"><p :class="{ loading: !failed }">{{ failed || 'loading the schedule…' }}</p></div>
  <div v-else-if="data.error" class="empty"><h2>No schedule</h2><p>{{ data.error }}</p></div>
  <template v-else>
    <p v-if="!data.daemon" class="warn">No daemon runs: nothing will be sent.</p>
    <p v-else-if="data.stale" class="warn">The daemon's last round was {{ when(data.last_round) }}.</p>
    <p v-else-if="data.daemon && !data.last_round" class="warn">The daemon has not finished a round yet.</p>
    <div v-if="!data.entries.length" class="empty"><p>No entries in {{ data.file }}</p></div>
    <div class="list">
      <section v-for="e in data.entries" :key="e.name" class="entry">
        <div class="t">{{ e.name }}</div>
        <div v-if="e.problem" class="warn">Wrong, does not run: {{ e.problem }}</div>
        <template v-else>
          <div class="meta"><code>{{ e.cron }}</code><span>to {{ e.to }}</span><span class="ago">next {{ when(e.next) }}</span></div>
          <div v-if="e.note" class="warn">{{ e.note }}</div>
          <div v-for="p in e.projects" :key="p.uuid" class="meta run">
            <span class="id">{{ p.short }}</span><span>{{ p.name }}</span><span v-if="!p.selected">(no longer selected)</span>
            <span v-if="p.result" class="st">{{ p.result }}</span><span v-if="p.detail">{{ p.detail }}</span>
            <span class="ago" :title="p.msg">{{ when(p.time) }}</span>
          </div>
        </template>
      </section>
    </div>
  </template>
</template>
