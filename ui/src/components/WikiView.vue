<!-- Wiki page list (from Agent Canvas wiki.vue): filter over title, path, tags and text. -->
<script setup>
import { store, ui, fp, hp } from '../store.js'
import { shown } from './wiki.js'
</script>

<template>
  <div v-if="!store.wiki" class="empty"><p class="loading">loading wiki…</p></div>
  <div v-else-if="!store.wiki.length" class="empty"><h2>No wiki</h2><p>This project has no <code>wiki/</code> pages yet.</p></div>
  <template v-else>
    <div class="bar"><input v-model="ui.q.wiki" type="search" placeholder="Filter pages"></div>
    <div class="list">
      <a v-for="p in shown" :key="p.slug" class="page" :href="hp('wiki/') + encodeURI(p.slug)">
        <div class="t">{{ p.title }}</div>
        <div class="meta">
          <span v-if="p.type" class="lbl">{{ p.type }}</span><span class="id">{{ p.rel }}</span>
          <span v-for="t in p.tags" :key="t">#{{ t }}</span><span class="ago">{{ p.updated }}</span>
        </div>
      </a>
    </div>
  </template>
</template>
