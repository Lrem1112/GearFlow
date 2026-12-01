<script setup lang="ts">
import { computed } from 'vue'

import StatusBadge from '@/components/StatusBadge.vue'
import type { ProjectDetail } from '@/types/entities'
import {
  PROJECT_STATUS_LABELS,
  PROJECT_STATUS_TONE,
  REQUEST_STATUS_LABELS,
  REQUEST_STATUS_TONE,
  REQUEST_TYPE_LABELS,
} from '@/types/labels'
import { formatDateRange } from '@/utils/format'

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
          <th scope="row">项目编号</th>
          <td><span class="gf-code-chip">{{ project.project_code }}</span></td>
        </tr>
        <tr>
          <th scope="row">项目名</th>
          <td>{{ project.name }}</td>
        </tr>
        <tr>
          <th scope="row">负责人</th>
          <td>{{ leadName }}</td>
        </tr>
        <tr>
          <th scope="row">档期</th>
          <td><span class="gf-num">{{ formatDateRange(project.planned_start, project.planned_end) }}</span></td>
        </tr>
        <tr>
          <th scope="row">成员数</th>
          <td>
            <span class="overview__members gf-num">{{ detail.members.length }} 人</span>
            <span v-if="memberNames" class="overview__member-names">{{ memberNames }}</span>
          </td>
        </tr>
        <tr>
          <th scope="row">项目状态</th>
          <td>
            <StatusBadge
              :tone="PROJECT_STATUS_TONE[project.project_status]"
              :label="PROJECT_STATUS_LABELS[project.project_status]"
            />
          </td>
        </tr>
        <tr>
          <th scope="row">申请状态</th>
          <td>
            <StatusBadge
              v-if="currentRequest"
              :tone="REQUEST_STATUS_TONE[currentRequest.request_status]"
              :label="`${REQUEST_STATUS_LABELS[currentRequest.request_status]} · ${REQUEST_TYPE_LABELS[currentRequest.request_type]}`"
            />
            <span v-else class="gf-muted">本项目还没有申请</span>
            <span v-if="currentRequest" class="overview__request-code gf-mono">
              {{ currentRequest.request_id }}
            </span>
          </td>
        </tr>
        <tr>
          <th scope="row">当前批次进度</th>
          <td>{{ batchProgress }}</td>
        </tr>
        <tr>
          <th scope="row">下一步动作</th>
          <td>{{ detail.next_action }}</td>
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
  margin-left: var(--gf-space-sm);
  color: var(--gf-color-ink-secondary);
}

@media (max-width: 768px) {
  .overview th {
    width: 108px;
  }
}
</style>
