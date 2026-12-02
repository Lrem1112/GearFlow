<script setup lang="ts">
import { computed, useId } from 'vue'
import { RouterLink } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import type { Batch } from '@/types/entities'
import {
  REQUEST_STATUS_LABELS,
  REQUEST_STATUS_TONE,
  REQUEST_TYPE_LABELS,
} from '@/types/labels'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{
  batches: Batch[]
  canEdit: boolean
  narrow: boolean
  reopening: boolean
}>()

const emit = defineEmits<{
  (event: 'view', batch: Batch): void
  (event: 'reopen', requestId: string): void
}>()

const noteId = useId()
const note = computed(() =>
  props.canEdit
    ? '待审批期间可点「修改清单」调整明细（版本号 +1 并重置核查）；被驳回的申请可点「修改后重提」保持原编号重开修改。'
    : '你不是本项目设备负责人：申请列表只读。',
)
</script>

<template>
  <StatePanel
    v-if="batches.length === 0"
    variant="empty"
    compact
    title="本项目还没有申请"
    reason="设备清单提交后会生成初始申请，后续补拍会生成追加申请。"
    next="项目负责人可在立项填报中提交设备清单。"
    :show-retry="false"
  />

  <div v-else class="requests">
    <div class="gf-table-wrap" role="region" tabindex="0" aria-label="项目申请列表">
      <table class="gf-table">
        <colgroup>
          <col style="width: 120px" />
          <col style="width: 64px" />
          <col />
          <col style="width: 150px" />
          <col style="width: 60px" />
          <col style="width: 250px" />
        </colgroup>
          <thead>
          <tr>
            <th scope="col">申请编号</th>
            <th scope="col">类型</th>
            <th scope="col">状态</th>
            <th scope="col" class="col-time">提交时间</th>
            <th scope="col" class="col-version">版本</th>
            <th scope="col">操作</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="batch in batches" :key="batch.request.request_id">
          <tr>
            <td><span class="gf-code-chip">{{ batch.request.request_id }}</span></td>
            <td>{{ REQUEST_TYPE_LABELS[batch.request.request_type] }}</td>
            <td>
              <StatusBadge
                :tone="REQUEST_STATUS_TONE[batch.request.request_status]"
                :label="REQUEST_STATUS_LABELS[batch.request.request_status]"
                size="sm"
              />
            </td>
            <td class="col-time">
              <span class="gf-num">{{ formatDateTime(batch.request.submitted_at) }}</span>
            </td>
            <td class="col-version">
              <span class="gf-mono">v{{ batch.request.version }}</span>
            </td>
            <td>
              <div class="requests__actions">
                <button type="button" class="gf-btn gf-btn--sm" @click="emit('view', batch)">
                  <AppIcon name="eye" :size="14" />
                  查看
                </button>
                <RouterLink
                  v-if="canEdit && batch.request.request_status === 'draft'"
                  class="gf-btn gf-btn--sm"
                  :to="{
                    path: '/projects/new',
                    query: {
                      project: batch.request.project_id,
                      mode: batch.request.request_type === 'supplement' ? 'append' : 'create',
                      request: batch.request.request_id,
                    },
                  }"
                >
                  继续填报
                </RouterLink>
                <RouterLink
                  v-if="canEdit && batch.request.request_status === 'pending_approval'"
                  class="gf-btn gf-btn--sm"
                  :to="{
                    path: '/projects/new',
                    query: {
                      project: batch.request.project_id,
                      mode: 'edit',
                      request: batch.request.request_id,
                    },
                  }"
                >
                  修改清单
                </RouterLink>
                <button
                  v-if="canEdit && batch.request.request_status === 'rejected'"
                  type="button"
                  class="gf-btn gf-btn--sm"
                  :disabled="reopening"
                  title="转为可编辑草稿后调整清单并重提（保留原申请编号）"
                  @click="emit('reopen', batch.request.request_id)"
                >
                  {{ reopening ? '处理中…' : '修改后重提' }}
                </button>
              </div>
            </td>
          </tr>
          <tr v-if="batch.request.reject_reason" class="requests__reason-row">
            <td colspan="6">驳回原因：{{ batch.request.reject_reason }}</td>
          </tr>
          </template>
        </tbody>
      </table>
    </div>
    <p :id="noteId" class="requests__note">{{ note }}</p>
  </div>
</template>

<style scoped>
.requests {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.requests__actions {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  justify-content: flex-end;
  gap: var(--gf-space-xs);
}

.requests__reason-row td {
  padding-top: var(--gf-space-xs);
  padding-bottom: var(--gf-space-sm);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
  font-size: var(--gf-text-micro);
  white-space: normal;
}

.requests__reason {
  margin-top: var(--gf-space-xs);
  max-width: 34ch;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  overflow-wrap: anywhere;
}

.requests__note {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  max-width: 78ch;
}

@media (max-width: 1279px) {
  .col-version {
    display: none;
  }
}

@media (max-width: 768px) {
  .col-time,
  .col-version {
    display: none;
  }
}
</style>
