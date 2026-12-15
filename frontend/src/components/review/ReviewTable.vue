<script setup lang="ts">
import { computed, useId } from 'vue'
import { RouterLink } from 'vue-router'

import StatusBadge from '@/components/StatusBadge.vue'
import type { Batch, BorrowLineView } from '@/types/entities'
import {
  CATEGORY_LABELS,
  LINE_STATUS_LABELS,
  LINE_STATUS_TONE,
  PHYSICAL_STATUS_LABELS,
  REQUEST_STATUS_LABELS,
  REQUEST_STATUS_TONE,
  REQUEST_TYPE_LABELS,
  REVIEW_RESULT_LABELS,
} from '@/types/labels'
import { formatDateRangeCompact, formatDateTime } from '@/utils/format'

/**
 * P3 device table: one semantic table, one <tbody> per batch (05 §1.3 group rows).
 * The group header row carries the request identity, status and batch counter and is
 * not selectable / not reviewable / not counted as a data row.
 *
 * One 44px data row per line: identity, model, category, the three status columns,
 * the compact window, and the row actions in the fixed right-hand column. The
 * diagnosis itself lives in the gate panel and in disabled-button titles, so the
 * table stays a decision surface instead of a second explanation column.
 */
const props = defineProps<{
  batches: Batch[]
  pendingId: string | null
  busyLineId: string | null
  actionsDisabled?: boolean
  avoidance?: boolean
}>()

const emit = defineEmits<{
  (event: 'review', line: BorrowLineView): void
  (event: 'clear', line: BorrowLineView): void
  (event: 'reallocate', line: BorrowLineView): void
  (event: 'cancel-line', line: BorrowLineView): void
}>()

const uid = useId()

function isPending(batch: Batch): boolean {
  return batch.request.request_id === props.pendingId
}

function groupId(batch: Batch): string {
  return uid + '-group-' + batch.request.request_id
}

function reviewBlockedReason(line: BorrowLineView): string {
  if (props.avoidance) {
    return '你是本项目设备负责人，不能核查或调配本项目'
  }
  if (line.lead_confirmation === 'pending') {
    return '该明细等待负责人确认调配，确认后回到「待核查」再核查'
  }
  return ''
}

function reallocateBlockedReason(line: BorrowLineView): string {
  if (props.avoidance) {
    return '你是本项目设备负责人，不能核查或调配本项目'
  }
  if (line.lead_confirmation === 'pending') {
    return '该明细已提出调配，等待负责人确认；确认或拒绝后可再次调配'
  }
  return ''
}

/** Disabled controls explain themselves: the row reason wins, loading comes second. */
function disabledTitle(reason: string): string | undefined {
  if (reason) return reason
  if (props.avoidance) return '你是本项目设备负责人，不能核查或调配本项目'
  return props.actionsDisabled ? '清单加载中，暂不可操作' : undefined
}

function canCancel(batch: Batch, line: BorrowLineView): boolean {
  const status = batch.request.request_status
  if (status !== 'approved' && status !== 'in_progress') return false
  return line.line_status === 'pending_review' || line.line_status === 'ready_for_checkout'
}

interface InlineReason {
  tone: 'danger' | 'warning' | 'success'
  text: string
}

function inlineReason(batch: Batch, line: BorrowLineView): InlineReason | null {
  if (line.line_status === 'cancelled') return null
  if (batch.request.request_status !== 'pending_approval') {
    if (line.lead_confirmation === 'rejected') {
      return { tone: 'danger', text: '负责人已拒绝调配' }
    }
    if (line.lead_confirmation === 'accepted') {
      return { tone: 'success', text: '负责人已接受调配' }
    }
    return null
  }
  if (line.lead_confirmation === 'pending') {
    return { tone: 'warning', text: '已发起调配，待负责人确认后可核查' }
  }
  if (line.lead_confirmation === 'rejected') {
    return { tone: 'danger', text: '负责人已拒绝调配，需重新协调实例' }
  }
  const conflict = line.conflicts[0]
  if (conflict) {
    return {
      tone: 'danger',
      text: `与 ${conflict.project_name}（${formatDateRangeCompact(conflict.start_date, conflict.end_date)}）档期冲突`,
    }
  }
  if (line.asset.physical_status !== 'available') {
    return {
      tone: 'danger',
      text: `当前为${PHYSICAL_STATUS_LABELS[line.asset.physical_status]}，暂不可借用`,
    }
  }
  if (line.lead_confirmation === 'accepted') {
    return {
      tone: 'success',
      text: line.review_result === 'passed' ? '负责人已接受调配' : '负责人已接受调配，可继续核查',
    }
  }
  return null
}

const batchGroups = computed(() =>
  props.batches.map((batch) => ({
    batch,
    rows: batch.lines.map((line) => ({
      line,
      reason: inlineReason(batch, line),
    })),
  })),
)
</script>

<template>
  <div
    class="review-table__region"
    role="region"
    aria-label="设备清单"
    tabindex="0"
    data-testid="review-table"
  >
    <table class="gf-table review-table" aria-label="设备清单">
      <colgroup>
        <col class="review-table__col-code" />
        <col />
        <col class="review-table__col-category" />
        <col class="review-table__col-state" />
        <col class="review-table__col-review" />
        <col class="review-table__col-dates" />
        <col class="review-table__col-actions" />
      </colgroup>

      <thead>
        <tr>
          <th scope="col">编号</th>
          <th scope="col">型号</th>
          <th scope="col">类别</th>
          <th scope="col">明细状态</th>
          <th scope="col">核查结果</th>
          <th scope="col">日期区间</th>
          <th scope="col" class="review-table__actions-head">操作</th>
        </tr>
      </thead>

      <tbody v-for="group in batchGroups" :key="group.batch.request.request_id">
        <tr class="review-table__group" :class="{ 'is-pending': isPending(group.batch) }">
          <th :id="groupId(group.batch)" scope="colgroup" colspan="7">
            <div class="review-table__group-inner">
              <span class="gf-code-chip">{{ group.batch.request.request_id }}</span>
              <StatusBadge size="sm" tone="neutral" :label="REQUEST_TYPE_LABELS[group.batch.request.request_type]" />
              <StatusBadge
                size="sm"
                :tone="REQUEST_STATUS_TONE[group.batch.request.request_status]"
                :label="REQUEST_STATUS_LABELS[group.batch.request.request_status]"
              />
              <span class="review-table__group-count">
                本批 <strong class="gf-num">{{ group.batch.review_done }}</strong
                >/<span class="gf-num">{{ group.batch.review_total }}</span> 已核查
              </span>
              <span class="review-table__group-time gf-mono">
                提交 {{ formatDateTime(group.batch.request.submitted_at) }}
              </span>
              <span v-if="isPending(group.batch)" class="review-table__group-flag">待审批 · 置顶</span>
              <span v-if="group.batch.request.reject_reason" class="review-table__group-reason">
                驳回理由：{{ group.batch.request.reject_reason }}
              </span>
            </div>
          </th>
        </tr>

        <tr v-for="{ line, reason } in group.rows" :key="line.line_id" class="review-table__row">
          <td>
            <span class="gf-code-chip">{{ line.asset.asset_code }}</span>
          </td>
          <td>
            <span class="review-table__model" :title="line.asset.type_name">
              {{ line.asset.type_name }}
            </span>
            <p
              v-if="reason"
              class="review-table__inline-note"
              :class="`is-${reason.tone}`"
            >
              {{ reason.text }}
            </p>
          </td>
          <td class="review-table__category">{{ CATEGORY_LABELS[line.asset.category_code] }}</td>
          <td>
            <StatusBadge
              size="sm"
              :tone="LINE_STATUS_TONE[line.line_status]"
              :label="LINE_STATUS_LABELS[line.line_status]"
            />
          </td>
          <td>
            <span
              class="review-table__result"
              :class="line.review_result === 'passed' ? 'is-passed' : 'is-unreviewed'"
            >
              <span class="review-table__result-dot" aria-hidden="true" />
              {{ REVIEW_RESULT_LABELS[line.review_result] }}
            </span>
          </td>
          <td class="review-table__dates gf-mono">
            {{ formatDateRangeCompact(line.planned_start, line.planned_end) }}
          </td>
          <td class="review-table__actions-cell">
            <div class="review-table__actions">
              <span v-if="line.line_status === 'cancelled'" class="gf-muted">—</span>
              <template v-else-if="isPending(group.batch)">
                <button
                  v-if="line.review_result === 'passed'"
                  type="button"
                  class="gf-btn gf-btn--sm gf-btn--quiet"
                  :disabled="actionsDisabled || busyLineId === line.line_id"
                  :title="disabledTitle('')"
                  :aria-label="'取消核查 ' + line.asset.asset_code"
                  @click="emit('clear', line)"
                >
                  取消核查
                </button>
                <button
                  v-else
                  type="button"
                  class="gf-btn gf-btn--sm"
                  :disabled="
                    actionsDisabled ||
                    busyLineId === line.line_id ||
                    line.lead_confirmation === 'pending'
                  "
                  :title="disabledTitle(reviewBlockedReason(line))"
                  :aria-label="'核查通过 ' + line.asset.asset_code"
                  @click="emit('review', line)"
                >
                  核查通过
                </button>
                <button
                  type="button"
                  class="gf-btn gf-btn--sm gf-btn--quiet"
                  :disabled="
                    actionsDisabled ||
                    busyLineId === line.line_id ||
                    line.lead_confirmation === 'pending'
                  "
                  :title="disabledTitle(reallocateBlockedReason(line))"
                  :aria-label="'调配 ' + line.asset.asset_code"
                  @click="emit('reallocate', line)"
                >
                  调配
                </button>
              </template>
              <template v-else>
                <RouterLink
                  class="gf-btn gf-btn--sm gf-btn--quiet"
                  :to="'/admin/assets/' + line.asset.asset_code"
                >
                  查看履历
                </RouterLink>
                <button
                  v-if="canCancel(group.batch, line)"
                  type="button"
                  class="gf-btn gf-btn--sm gf-btn--quiet"
                  :disabled="actionsDisabled || busyLineId === line.line_id"
                  :aria-label="'取消预约 ' + line.asset.asset_code"
                  @click="emit('cancel-line', line)"
                >
                  取消预约
                </button>
              </template>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.review-table__region {
  width: 100%;
  overflow: auto;
  overscroll-behavior: contain;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

/* Column roles (UI 整改计划 §2.1): explicit widths, model takes the remainder
   with a 180px floor, the action column is fixed at the widest button group. */
.review-table {
  width: 100%;
  min-width: 940px;
  table-layout: fixed;
}

.review-table__col-code {
  width: 116px;
}

.review-table__col-category {
  width: 80px;
}

.review-table__col-state {
  width: 116px;
}

.review-table__col-review {
  width: 88px;
}

.review-table__col-dates {
  width: 156px;
}

.review-table__col-actions {
  width: 204px;
}

.review-table__group th {
  height: auto;
  padding: var(--gf-space-sm) var(--gf-space-md);
  background-color: var(--gf-color-surface-soft);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  font-weight: var(--gf-weight-regular);
}

.review-table tbody:first-of-type .review-table__group th {
  border-top: 0;
}

.review-table__group.is-pending th {
  background-color: var(--gf-color-primary-subtle);
}

.review-table__group-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.review-table__group-count {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.review-table__group-count strong {
  color: var(--gf-color-ink);
  font-weight: var(--gf-weight-semibold);
}

.review-table__group-time {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
}

.review-table__group-flag {
  padding: 1px 6px;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
}

.review-table__group-reason {
  color: var(--gf-color-danger);
  font-size: var(--gf-text-micro);
}

.review-table__row td {
  height: var(--gf-table-row-height);
  padding-top: var(--gf-space-sm);
  padding-bottom: var(--gf-space-sm);
}

.review-table__model {
  display: block;
  overflow: hidden;
  color: var(--gf-color-ink);
  font-weight: var(--gf-weight-medium);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.review-table__inline-note {
  margin-top: 2px;
  font-size: var(--gf-text-badge);
  line-height: 1.35;
}

.review-table__inline-note.is-danger {
  color: var(--gf-color-danger);
}

.review-table__inline-note.is-warning {
  color: var(--gf-color-warning-ink);
}

.review-table__inline-note.is-success {
  color: var(--gf-color-success-ink);
}

.review-table__result {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--gf-text-micro);
  white-space: nowrap;
}

.review-table__result-dot {
  width: 6px;
  height: 6px;
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-ink-muted);
}

.review-table__result.is-passed {
  color: var(--gf-color-success-ink);
  font-weight: var(--gf-weight-medium);
}

.review-table__result.is-passed .review-table__result-dot {
  background-color: var(--gf-color-success);
}

.review-table__result.is-unreviewed {
  color: var(--gf-color-ink-secondary);
}

.review-table__category {
  white-space: nowrap;
}

.review-table__dates {
  white-space: nowrap;
}

/* The action column keeps its right edge while the table scrolls sideways
   (1600–1800 keeps the gate aside open, so the table can be narrower than 1084). */
.review-table__actions-head,
.review-table__actions-cell {
  position: sticky;
  right: 0;
  background-color: var(--gf-color-surface);
  box-shadow: -1px 0 0 var(--gf-color-hairline);
}

.review-table__actions-head {
  background-color: var(--gf-color-surface-soft);
  text-align: right;
}

.review-table__row:hover .review-table__actions-cell {
  background-color: var(--gf-color-surface-soft);
}

.review-table__actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  justify-items: end;
  align-items: center;
  gap: var(--gf-space-xs);
  white-space: nowrap;
}

.review-table__actions .gf-btn {
  flex: none;
}

@media (max-width: 1023px) {
  /* Read-only below the desktop breakpoint (05 A.5): the action column leaves
     the table instead of sitting there empty. */
  .review-table__actions-head,
  .review-table__actions-cell {
    display: none;
  }

  .review-table {
    min-width: 852px;
  }

  .review-table__col-actions {
    width: 0;
  }
}
</style>
