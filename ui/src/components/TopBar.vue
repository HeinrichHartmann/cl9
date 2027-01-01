<script setup>
import { onUnmounted, ref, watch } from 'vue'
import { ago, hp, mode, refreshProjects, reload, route, store } from '../store.js'
import { ordered, stateOf } from '../projects.js'
const NAV = [['tasks', 'Tasks'], ['wiki', 'Wiki'], ['slides', 'Slides']]
const open = ref(false)
// A time of today without its date: a state of yesterday must not look like one of now.
const clock = (t, seconds) => {
  const d = new Date(t), hm = { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', ...(seconds && { second: '2-digit' }) }
  return d.toDateString() === new Date().toDateString() ? d.toLocaleTimeString([], hm) : d.toLocaleString([], { month: 'short', day: 'numeric', ...hm })
}
// Global mode: the logo opens the project selector (`cl9 global ui`); in one project it is just home.
function toggle(e) {
  if (mode.value !== 'global') return
  e.preventDefault()
  open.value = !open.value
}
// The server answers with what it knows and asks the other machines meanwhile, so an open selector asks again.
let timer = null
watch(open, (now) => {
  clearInterval(timer)
  if (!now) return
  refreshProjects()
  timer = setInterval(refreshProjects, 3000)
})
onUnmounted(() => clearInterval(timer))
const away = (p) => (p.problem ? p.problem + (p.seen ? ', last seen ' + ago(p.seen) + ' ago' : '') : '')
const pick = (id) => { open.value = false; location.hash = '#/p/' + encodeURIComponent(id) + '/' + (route.value.top === 'projects' ? 'tasks' : route.value.top) }
</script>

<template>
  <header class="top">
    <a class="logo" :href="hp('tasks')" title="cl9" @click="toggle">cl9 <span>{{ store.project }}<b v-if="mode === 'global'" class="caret">▾</b></span></a>
    <nav>
      <a v-for="[k, name] in NAV" :key="k" :href="hp(k)" :class="{ on: route.top === k }" @click="open = false">{{ name }}</a>
      <a v-if="mode === 'global'" :href="hp('cron')" :class="{ on: route.top === 'cron' }" @click="open = false">Cron</a>
    </nav>
    <div class="conn" :class="{ off: !store.live }" role="status">
      <i class="dot" />
      <span class="what">{{ store.live ? 'connected' : 'offline' }} since {{ clock(store.since) }}<template v-if="store.heard"> · state as of {{ clock(store.heard, true) }}</template></span>
      <button type="button" class="reload" aria-label="Refresh" title="Reconnect and fetch all again" @click="reload">↻<span> Refresh</span></button>
    </div>
  </header>
  <div v-if="open" class="picker-bg" @click="open = false">
    <div class="picker" @click.stop>
      <a v-for="p in ordered(store.projects)" :key="p.uuid + p.machine" class="pick" :class="{ on: p.uuid === route.pid, off: stateOf(p) === 'stopped' }" @click="pick(p.uuid)">
        <span class="pid">{{ p.short }}</span><span class="pname">{{ p.name }}
          <small v-if="p.machine || p.problem" class="where">{{ p.machine }}<b v-if="p.problem"> · {{ away(p) }}</b></small>
        </span>
        <span v-if="p.master" class="ms" :class="'ms-' + p.master">{{ p.master }}</span>
        <span v-if="p.tasks_provider === 'none'" class="pn">no tasks</span>
        <span v-else-if="p.open !== null" class="pn">{{ p.open }} open</span>
      </a>
      <a class="pick all" :href="hp('projects')" @click="open = false">All projects: stop, start, restart…</a>
    </div>
  </div>
</template>
