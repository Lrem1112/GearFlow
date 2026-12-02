<script setup lang="ts">
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import type { Batch, BorrowLineView, RequestStatus } from '@/types/entities'
import {
  DISRUPTION_STATUS_LABELS,
  LINE_STATUS_LABELS,
  LINE_STATUS_TONE,
  REQUEST_STATUS_LABELS,
  REQUEST_STATUS_TONE,
  REQUEST_TYPE_LABELS,
  REVIEW_RESULT_LABELS,
  REVIEW_RESULT_TONE,
} from '@/types/labels'

const props = defineProps<{
  batches: Batch[]
  canAct: boolean
  narrow: boolean
  busyLineId: string | null
}>()

const emit = defineEmits<{
  (event: 'cancel', line: BorrowLineView): void
}>()

const cancellableStatuses = ['pending_review', 'ready_for_checkout']

/** Same-year ranges drop the repeated year so the date column never wraps. */
function compactRange(start: string, end: string): string {
  if (start.slice(0, 4) === end.slice(0, 4)) return start + ' → ' + end.slice(5)
  return start + ' → ' + end
}

function requestStatusOf(line: BorrowLineView): RequestStatus | null {
  return props.batches.find((batch) => batch.request.request_id === line.request_id)?.request
    .request_status ?? null
}

/** Anything not yet checked out can be released, approved batch or not; a draft is edited in P7 instead. */
function canCancel(line: BorrowLineView): boolean {
  if (!props.canAct || props.narrow) return false
  if (!cancellableStatuses.includes(line.line_status)) return false
  return requestStatusOf(line) !== 'draft'
}

function cancelDisabledReason(line: BorrowLineView): string {
  if (requestStatusOf(line) === 'draft') return '草稿还没提交，直接在立项填报里删改这一行。'
  return '该明细当前不能取消预约。'
}
</script>

<template>
  <StatePanel
    v-if="batches.length === 0"
    variant="empty"
    compact
    title="本项目还没有设备明细"
    reason="申请提交后会按批次列出每一台具体设备。"
    next="项目负责人可在立项填报中填写设备清单。"
    :show-retry="false"
  />

  <div v-else class="gf-table-wrap" role="region" tabindex="0" aria-label="项目设备明细">
    <table class="gf-table lines">
      <colgroup>
        <col style="width: 100px" />
        <col />
        <col style="width: 104px" />
        <col style="width: 150px" />
        <col style="width: 104px" />
        <col style="width: 136px" />
      </colgroup>
      <thead>
        <tr>
          <th scope="col">资产编号</th>
          <th scope="col" class="col-model">型号</th>
          <th scope="col">明细状态</th>
          <th scope="col">计划档期</th>
          <th scope="col" class="col-review">核查结果</th>
          <th scope="col" class="lines__actions-head">操作</th>
        </tr>
      </thead>
      <tbody v-for="batch in batches" :key="batch.request.request_id">
        <tr class="lines__group">
          <th :colspan="narrow ? 4 : 6" scope="colgroup">
            <span class="lines__group-code gf-mono">{{ batch.request.request_id }}</span>
            <span>{{ REQUEST_TYPE_LABELS[batch.request.request_type] }}</span>
            <StatusBadge
              :tone="REQUEST_STATUS_TONE[batch.request.request_status]"
              :label="REQUEST_STATUS_LABELS[batch.request.request_status]"
              size="sm"
            />
            <span class="lines__group-meta gf-num">
              本批 {{ batch.review_done }}/{{ batch.review_total }} 已核查 · {{ batch.review_total }} 件
            </span>
          </th>
        </tr>
        <template v-for="line in batch.lines" :key="line.line_id">
          <tr>
            <td><span class="gf-code-chip">{{ line.asset.asset_code }}</span></td>
            <td class="col-model" :title="line.asset.type_name">{{ line.asset.type_name }}</td>
            <td>
              <div class="lines__status-cell">
                <StatusBadge
                  :tone="LINE_STATUS_TONE[line.line_status]"
                  :label="LINE_STATUS_LABELS[line.line_status]"
                  size="sm"
                />
                <StatusBadge
                  v-if="line.disruption"
                  tone="danger"
                  :label="DISRUPTION_STATUS_LABELS[line.disruption.status]"
                  size="sm"
                />
              </div>
            </td>
            <td>
              <span class="gf-num lines__dates">
                {{ compactRange(line.planned_start, line.planned_end) }}
              </span>
            </td>
            <td class="col-review">
              <StatusBadge
                :tone="REVIEW_RESULT_TONE[line.review_result]"
                :label="REVIEW_RESULT_LABELS[line.review_result]"
                size="sm"
              />
            </td>
            <td>
              <div class="lines__actions">
                <template v-if="line.line_status === 'checked_out'">
                  <StatusBadge
                    v-if="line.return_declaration"
                    tone="info"
                    label="已申请归还"
                    size="sm"
                  />
                  <span v-else class="gf-muted">—</span>
                </template>

                <button
                  v-else-if="canCancel(line)"
                  type="button"
                  class="gf-btn gf-btn--sm"
                  :disabled="busyLineId === line.line_id"
                  @click="emit('cancel', line)"
                >
                  {{ busyLineId === line.line_id ? '处理中…' : '取消预约' }}
                </button>

                <button
                  v-else-if="
                    canAct &&
                    !narrow &&
                    requestStatusOf(line) === 'draft' &&
                    cancellableStatuses.includes(line.line_status)
                  "
                  type="button"
                  class="gf-btn gf-btn--sm"
                  disabled
                  :title="cancelDisabledReason(line)"
                  :aria-label="`取消预约：${cancelDisabledReason(line)}`"
                >
                  取消预约
                </button>

                <span v-else class="gf-muted">—</span>
              </div>
            </td>
          </tr>
          <tr v-if="line.disruption" class="lines__disruption-row">
            <td :colspan="narrow ? 4 : 6">
              <span class="lines__disruption-text">
                原预约受阻（{{ DISRUPTION_STATUS_LABELS[line.disruption.status] }}）：{{ line.disruption.reason }}。{{
                  canCancel(line)
                    ? '可点击右侧「取消预约」释放本条后另选其他设备，或等待库管维修复核放行。'
                    : '请等待库管维修复核放行或联系项目负责人改选设备。'
                }}
              </span>
            </td>
          </tr>
        </template>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.lines {
  table-layout: fixed;
  width: 100%;
}

.lines__group th {
  height: var(--gf-control-height);
  background-color: var(--gf-color-surface-soft);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  color: var(--gf-color-ink-secondary);
  font-weight: var(--gf-weight-medium);
  white-space: normal;
}

.lines__group th > span,
.lines__group th > .gf-badge {
  margin-right: var(--gf-space-sm);
}

.lines__group-code {
  color: var(--gf-color-ink);
}

.lines__group-meta {
  color: var(--gf-color-ink-secondary);
}

.lines__dates {
  white-space: nowrap;
}

.lines__actions-head {
  text-align: center;
}

.lines__actions {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  justify-content: flex-end;
  gap: var(--gf-space-xs);
}

.lines__state {
  display: inline-flex;
}

.lines__status-cell {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gf-space-xs);
}

.lines__disruption-row td {
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
  font-size: var(--gf-text-micro);
}

.lines__disruption-text {
  display: block;
  line-height: 1.45;
}

.col-model {
  max-width: 180px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

@media (max-width: 1279px) {
  .col-model {
    display: none;
  }
}

@media (max-width: 768px) {
  .col-model,
  .col-review {
    display: none;
  }

  .lines__touch {
    min-height: var(--gf-control-height-touch);
  }

  .lines__group th {
    height: auto;
    padding-top: var(--gf-space-sm);
    padding-bottom: var(--gf-space-sm);
  }
}
</style>
