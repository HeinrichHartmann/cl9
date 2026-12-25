<script setup>
import { store, fp, hp } from '../store.js'
</script>

<template>
  <div v-if="!store.slides" class="empty"><p class="loading">loading slides…</p></div>
  <div v-else-if="!store.slides.length" class="empty">
    <h2>No slides yet</h2>
    <p>Decks live in <code>slides/&lt;yyyy-mm-dd-name&gt;/slides.md</code> (Slidev Markdown: frontmatter with
      <code>title</code> and <code>date</code>, slides separated by <code>---</code>).</p>
  </div>
  <div v-else class="list">
    <a v-for="d in store.slides" :key="d.deck" class="page" :href="hp('slides/') + encodeURIComponent(d.deck) + '/1'">
      <div class="t">{{ d.title }}</div>
      <div class="meta"><span>{{ d.date }}</span><span class="id">{{ d.deck }}</span></div>
    </a>
  </div>
</template>
