<script setup>
import { onUnmounted, ref, watch } from 'vue'
import { ago, hp, mode, refreshProjects, route, store } from '../store.js'
const NAV = [['tasks', 'Tasks'], ['wiki', 'Wiki'], ['slides', 'Slides']]
const open = ref(false)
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
const pick = (id) => { open.value = false; location.hash = '#/p/' + encodeURIComponent(id) + '/' + route.value.top }
</script>

<template>
  <header class="top">
    <a class="logo" :href="hp('tasks')" title="cl9" @click="toggle">cl9 <span>{{ store.project }}<b v-if="mode === 'global'" class="caret">▾</b></span><i class="dot" :class="{ on: store.live }" :title="store.live ? 'live' : 'offline'" /></a>
    <nav>
      <a v-for="[k, name] in NAV" :key="k" :href="hp(k)" :class="{ on: route.top === k }" @click="open = false">{{ name }}</a>
      <a v-if="mode === 'global'" :href="hp('cron')" :class="{ on: route.top === 'cron' }" @click="open = false">Cron</a>
    </nav>
  </header>
  <div v-if="open" class="picker-bg" @click="open = false">
    <div class="picker" @click.stop>
      <a v-for="p in store.projects" :key="p.uuid + p.machine" class="pick" :class="{ on: p.uuid === route.pid }" @click="pick(p.uuid)">
        <span class="pid">{{ p.short }}</span><span class="pname">{{ p.name }}
          <small v-if="p.machine || p.problem" class="where">{{ p.machine }}<b v-if="p.problem"> · {{ away(p) }}</b></small>
        </span>
        <span v-if="p.master" class="ms" :class="'ms-' + p.master">{{ p.master }}</span>
        <span v-if="p.tasks_provider === 'none'" class="pn">no tasks</span>
        <span v-else-if="p.open !== null" class="pn">{{ p.open }} open</span>
      </a>
    </div>
  </div>
</template>
