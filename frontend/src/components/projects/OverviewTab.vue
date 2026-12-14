<script setup lang="ts">
import { computed } from 'vue'

import type { ProjectDetail } from '@/types/entities'

const props = defineProps<{
  detail: ProjectDetail
  leadName: string
  batchProgress: string
}>()

const project = computed(() => props.detail.project)
const currentRequest = computed(() => props.detail.batches[0]?.request ?? null)
const memberNames = computed(() =>
  props.detail.members.map((member) => member.display_name).join('、'),
)
</script>

<template>
  <div class="gf-table-wrap" role="region" tabindex="0" aria-label="项目概览">
    <table class="gf-table overview">
      <tbody>
        <tr>
          <th scope="row">项目成员</th>
          <td>
            <span class="overview__members gf-num">{{ detail.members.length }} 人</span>
            <span v-if="memberNames" class="overview__member-names">{{ memberNames }}</span>
          </td>
        </tr>
        <tr>
          <th scope="row">当前批次与进度</th>
          <td>
            <span v-if="currentRequest" class="overview__request-code gf-mono">
              {{ currentRequest.request_id }}
            </span>
            <span>{{ batchProgress }}</span>
          </td>
        </tr>
        <tr>
          <th scope="row">下一步建议动作</th>
          <td>{{ detail.next_action }}</td>
        </tr>
        <tr v-if="project.description">
          <th scope="row">项目简介</th>
          <td>{{ project.description }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.overview th {
  width: 148px;
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
  font-weight: var(--gf-weight-medium);
}

.overview td {
  height: auto;
  min-height: var(--gf-table-row-height);
  padding-top: var(--gf-space-sm);
  padding-bottom: var(--gf-space-sm);
  overflow-wrap: anywhere;
}

.overview__members {
  color: var(--gf-color-ink);
}

.overview__member-names {
  display: block;
  margin-top: var(--gf-space-xs);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.overview__request-code {
  margin-right: var(--gf-space-sm);
  color: var(--gf-color-ink-secondary);
}

@media (max-width: 768px) {
  .overview th {
    width: 108px;
  }
}
</style>
