<script setup lang="ts">
import StatePanel from '@/components/StatePanel.vue'
import type { Tone } from '@/types/labels'
import { formatDateTime } from '@/utils/format'

interface TimelineEvent {
  id: string
  at: string
  action: string
  actor: string
  target: string
  result: string
  tone: Tone
}

defineProps<{ events: TimelineEvent[] }>()
</script>

<template>
  <StatePanel
    v-if="events.length === 0"
    variant="empty"
    compact
    title="本项目还没有时间线事件"
    reason="提交申请、出库、验收与归档都会记入流转履历。"
    next="完成一次申请提交或交接后回本页查看。"
    :show-retry="false"
  />

  <div v-else class="gf-table-wrap" role="region" tabindex="0" aria-label="项目时间线">
    <table class="gf-table timeline">
      <thead>
        <tr>
          <th scope="col">时间</th>
          <th scope="col">事件</th>
          <th scope="col" class="col-actor">操作人</th>
          <th scope="col">对象</th>
          <th scope="col">结果</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="event in events" :key="event.id">
          <td><span class="gf-num timeline__at">{{ formatDateTime(event.at) }}</span></td>
          <td>{{ event.action }}</td>
          <td class="col-actor">{{ event.actor }}</td>
          <td>
            <span v-if="event.target.startsWith('PRJ-') || event.target.startsWith('REQ-')" class="gf-code-chip">
              {{ event.target }}
            </span>
            <span v-else class="gf-mono">{{ event.target }}</span>
          </td>
          <td>
            <span class="timeline__result" :class="`is-${event.tone}`">
              <span class="timeline__dot" aria-hidden="true" />
              {{ event.result }}
            </span>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.timeline__at {
  white-space: nowrap;
}

.timeline__result {
  display: inline-flex;
  align-items: flex-start;
  gap: var(--gf-space-xs);
  color: var(--gf-color-ink-secondary);
  overflow-wrap: anywhere;
}

.timeline__dot {
  width: var(--gf-dot-size);
  height: var(--gf-dot-size);
  margin-top: 0.55em;
  flex: none;
  border-radius: var(--gf-radius-pill);
  background-color: currentColor;
}

.timeline__result.is-success {
  color: var(--gf-color-success-ink);
}

.timeline__result.is-info {
  color: var(--gf-color-info);
}

.timeline__result.is-warning {
  color: var(--gf-color-warning-ink);
}

.timeline__result.is-danger {
  color: var(--gf-color-danger);
}

.timeline__result.is-neutral {
  color: var(--gf-color-ink-secondary);
}

@media (max-width: 768px) {
  .col-actor {
    display: none;
  }
}
</style>
