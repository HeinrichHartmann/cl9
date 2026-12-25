<!-- Tasks board (from Agent Canvas issues.vue, read-only): one column per status on a phone, four side by side on wide screens. -->
<script setup>
import { ago, store, ui, fp, hp } from '../store.js'
import { columns } from './tasks.js'
</script>

<template>
  <div v-if="!store.tasks" class="empty"><p class="loading">loading tasks…</p></div>
  <div v-else-if="store.tasks.state !== 'ok'" class="empty"><h2>No tasks</h2><p>{{ store.tasks.hint }}</p></div>
  <template v-else>
    <div class="bar"><input v-model="ui.q.tasks" type="search" placeholder="Filter tasks"></div>
    <div class="cols">
      <section v-for="c in columns" :key="c.key" class="col" :class="'col-' + c.key">
        <h3 @click="ui.fold[c.key] = !ui.fold[c.key]">{{ ui.fold[c.key] ? '▸' : '▾' }} {{ c.name }} <span class="n">{{ c.items.length }}</span></h3>
        <template v-if="!ui.fold[c.key]">
          <a v-for="i in c.items" :key="i.id" class="issue" :class="'p' + i.priority" :href="hp('tasks/') + encodeURIComponent(i.id)">
            <div class="t">{{ i.title }}</div>
            <div class="meta">
              <span class="prio">P{{ i.priority }}</span><span>{{ i.issue_type }}</span><span class="id">{{ i.id }}</span>
              <span v-for="l in i.labels || []" :key="l" class="lbl">{{ l }}</span>
              <span v-if="i.comment_count">💬{{ i.comment_count }}</span><span class="ago">{{ ago(i.updated_at) }}</span>
            </div>
          </a>
          <div v-if="!c.items.length" class="none">—</div>
        </template>
      </section>
    </div>
  </template>
</template>
