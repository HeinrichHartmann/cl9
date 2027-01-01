<!-- All projects by what their agent does, with stop, start and restart (ADR 0033). -->
<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { act, actions, loadActions, refreshProjects, store } from '../store.js'
import { buttons, grouped, pending, question } from '../projects.js'
import PinPad from './PinPad.vue'

const LABEL = { start: 'Start', stop: 'Stop', restart: 'Restart', cancel: 'Cancel' }
const HEADING = { blocked: 'Blocked', working: 'Working', idle: 'Idle', stopped: 'Stopped' }
const failed = ref({})   // uuid -> what the server refused
const held = ref(null)   // what waits for the PIN
async function send(uuid, name) {
  delete failed.value[uuid]
  const why = await act(uuid, name)
  if (why === 'locked') held.value = { uuid, name }
  else if (why) failed.value[uuid] = why
}
function press(p, name) {
  const q = question(p, name)
  if (q && !window.confirm(q)) return
  if (actions.unlocked) send(p.uuid, name)
  else held.value = { uuid: p.uuid, name }
}
function unlocked() {
  const { uuid, name } = held.value
  held.value = null
  send(uuid, name)
}
const look = () => { refreshProjects(); loadActions() }
let timer = null
watch(() => store.reloads, look)
onMounted(() => { look(); timer = setInterval(refreshProjects, 3000) })
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <p v-if="!actions.enabled" class="warn">No actions here: they need a daemon with a PIN (<code>--pin</code>).</p>
  <section v-for="g in grouped(store.projects)" :key="g.state" class="group">
    <h3 :class="'ms-' + g.state">{{ HEADING[g.state] }} <span class="n">{{ g.projects.length }}</span></h3>
    <div v-for="p in g.projects" :key="p.uuid + p.machine" class="entry proj">
      <a class="t" :href="'#/p/' + encodeURIComponent(p.uuid) + '/tasks'">{{ p.name }}</a>
      <span v-if="pending(p)" class="doing" role="status">{{ pending(p) }}</span>
      <span class="btns">
        <button v-for="b in buttons(p, actions.enabled)" :key="b" type="button" :class="b" @click="press(p, b)">{{ LABEL[b] }}</button>
      </span>
      <div v-if="p.machine || p.problem" class="meta"><span>{{ p.machine }}</span><span v-if="p.problem">{{ p.problem }}</span></div>
      <div v-if="failed[p.uuid] || p.error" class="warn">{{ failed[p.uuid] || p.error }}</div>
    </div>
  </section>
  <PinPad v-if="held" @done="unlocked" @close="held = null" />
</template>
