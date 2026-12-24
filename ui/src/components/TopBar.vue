<script setup>
import { route, store } from '../store.js'
const NAV = [['tasks', 'Tasks'], ['wiki', 'Wiki'], ['slides', 'Slides']]
</script>

<template>
  <header class="top">
    <!-- Room for a project dropdown later (cl9 global ui). -->
    <a class="logo" href="#/tasks" title="cl9">cl9 <span>{{ store.project }}</span><i class="dot" :class="{ on: store.live }" :title="store.live ? 'live' : 'offline'" /></a>
    <nav>
      <a v-for="[k, name] in NAV" :key="k" :href="'#/' + k" :class="{ on: route.top === k }">{{ name }}</a>
    </nav>
  </header>
</template>
