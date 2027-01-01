<script setup>
import { watchEffect } from 'vue'
import { ago, connect, load, mode, ready, route, store } from './store.js'
import TopBar from './components/TopBar.vue'
import TasksView from './components/TasksView.vue'
import TaskCard from './components/TaskCard.vue'
import WikiView from './components/WikiView.vue'
import WikiCard from './components/WikiCard.vue'
import SlidesView from './components/SlidesView.vue'
import DeckView from './components/DeckView.vue'
import CronView from './components/CronView.vue'
import ProjectsView from './components/ProjectsView.vue'

connect()
// Load each data set the first time its tab is visited (tasks first: bd is the slow one); live events keep them current.
watchEffect(() => { if (ready.value && !['cron', 'projects'].includes(route.value.top)) load(route.value.top) })
</script>

<template>
  <TopBar />
  <main v-if="ready">
    <p v-if="store.stale && !['cron', 'projects'].includes(route.top)" class="warn" role="status">
      <template v-if="store.stale.problem">{{ store.stale.machine }}: {{ store.stale.problem }}<template v-if="store.stale.seen">, last seen {{ ago(store.stale.seen) }} ago</template>. Not up to date.</template>
      <template v-else>Connecting to {{ store.stale.machine }}…</template>
    </p>
    <template v-if="route.top === 'tasks'">
      <TaskCard v-if="route.parts[0]" :id="route.parts[0]" />
      <TasksView v-else />
    </template>
    <template v-else-if="route.top === 'wiki'">
      <WikiCard v-if="route.parts.length" :slug="route.parts.join('/')" />
      <WikiView v-else />
    </template>
    <CronView v-else-if="route.top === 'cron' && mode === 'global'" />
    <ProjectsView v-else-if="route.top === 'projects' && mode === 'global'" />
    <template v-else>
      <DeckView v-if="route.parts[0]" :deck="route.parts[0]" :n="parseInt(route.parts[1], 10) || 1" />
      <SlidesView v-else />
    </template>
  </main>
</template>
