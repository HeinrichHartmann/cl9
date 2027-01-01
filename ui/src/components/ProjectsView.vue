<!-- All projects by what their agent does, with stop, start and restart (ADR 0033). Rows stay where they are. -->
<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { act, actions, loadActions, refreshProjects, store } from '../store.js'
import { arrange, buttons, cancellable, freeze, keyOf, pending, question, run, stateOf } from '../projects.js'
import PinPad from './PinPad.vue'

const LABEL = { start: 'Start', stop: 'Stop', restart: 'Restart' }
const failed = reactive({})   // uuid -> what the server refused
const mine = reactive({})     // uuid -> what was pressed here and is not answered yet
const calling = reactive({})  // uuid -> its cancel is on the way
const held = ref(null)        // what waits for the PIN
const order = ref(null)       // null until the list was fetched for this page
const rows = computed(() => (order.value ? arrange(store.projects, order.value) : []))
async function send(uuid, name) {
  delete failed[uuid]
  const why = await run(mine, uuid, name, act)
  if (why === 'locked') held.value = { uuid, name }
  else if (why) failed[uuid] = why
}
function press(p, name) {
  const q = question(p, name)
  if (q && !window.confirm(q)) return
  if (actions.unlocked) send(p.uuid, name)
  else held.value = { uuid: p.uuid, name }
}
async function cancel(uuid) {
  delete failed[uuid]
  calling[uuid] = true
  const why = await act(uuid, 'cancel')
  delete calling[uuid]
  if (why === 'locked') failed[uuid] = 'Locked: press the button again after unlocking.'
  else if (why) failed[uuid] = why
}
function unlocked() {
  const { uuid, name } = held.value
  held.value = null
  send(uuid, name)
}
// The page was loaded, or the refresh button pressed: only then are the rows put in order.
async function look() {
  loadActions()
  await refreshProjects()
  order.value = freeze(store.projects)
}
let timer = null
watch(() => store.reloads, look)
onMounted(() => { look(); timer = setInterval(refreshProjects, 3000) })
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <p v-if="actions.known && !actions.enabled" class="warn">No actions here: they need a daemon with a PIN (<code>--pin</code>).</p>
  <div v-for="p in rows" :key="keyOf(p)" class="entry proj">
    <div class="line">
      <a class="t" :href="'#/p/' + encodeURIComponent(p.uuid) + '/tasks'">{{ p.name }}</a>
      <span class="btns">
        <button v-for="b in buttons(p, actions.enabled, mine[p.uuid])" :key="b.name" type="button" :class="b.name" :disabled="b.disabled" @click="press(p, b.name)">{{ LABEL[b.name] }}</button>
      </span>
    </div>
    <div class="status">
      <span class="st" :class="'ms-' + stateOf(p)">{{ stateOf(p) }}</span>
      <span class="doing" role="status"><template v-if="pending(p, mine[p.uuid])"><i class="spin" aria-hidden="true" />{{ pending(p, mine[p.uuid]) }}</template></span>
      <button v-if="cancellable(p, actions.enabled)" type="button" class="cancel" :disabled="calling[p.uuid]" @click="cancel(p.uuid)">Cancel</button>
    </div>
    <div v-if="p.machine || p.problem" class="meta"><span>{{ p.machine }}</span> <span v-if="p.problem">{{ p.problem }}</span></div>
    <div v-if="!pending(p, mine[p.uuid]) && (failed[p.uuid] || p.error)" class="warn">{{ failed[p.uuid] || p.error }}</div>
  </div>
  <PinPad v-if="held" @done="unlocked" @close="held = null" />
</template>
