<!-- The keypad that unlocks the actions on this device (ADR 0033). It sends by itself once the PIN has all its digits. -->
<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { actions, unlock } from '../store.js'

const emit = defineEmits(['done', 'close'])
const pin = ref('')
const note = ref('')
const sending = ref(false)
async function press(d) {
  if (sending.value || pin.value.length >= actions.digits) return
  note.value = ''
  pin.value += d
  if (pin.value.length < actions.digits) return
  sending.value = true
  note.value = await unlock(pin.value)
  sending.value = false
  pin.value = ''
  if (!note.value) emit('done')
}
const del = () => { pin.value = pin.value.slice(0, -1) }
function key(e) {
  if (/^[0-9]$/.test(e.key)) press(e.key)
  else if (e.key === 'Backspace') del()
  else if (e.key === 'Escape') emit('close')
}
onMounted(() => window.addEventListener('keydown', key))
onUnmounted(() => window.removeEventListener('keydown', key))
</script>

<template>
  <div class="pin-bg" @click="emit('close')">
    <div class="pin" role="dialog" aria-label="Enter PIN" @click.stop>
      <p>Enter PIN</p>
      <p class="note" role="status">{{ note }}</p>
      <div class="dots" aria-hidden="true"><span v-for="i in actions.digits" :key="i" :class="{ on: i <= pin.length }" /></div>
      <div class="pad">
        <button v-for="d in '123456789'" :key="d" type="button" @click="press(d)">{{ d }}</button>
        <button type="button" class="ghost" @click="emit('close')">Cancel</button>
        <button type="button" @click="press('0')">0</button>
        <button type="button" class="ghost" aria-label="Delete" @click="del">⌫</button>
      </div>
    </div>
  </div>
</template>
