<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import Drawer from '@/components/Drawer.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { confirmChange, getProject, listAssets, toApiError } from '@/api'
import type { ApiError } from '@/api'
import { useResource } from '@/composables/useResource'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type { AssetView, BorrowLineView, LeadDecision, ProjectDetail } from '@/types/entities'
import {
  CATEGORY_LABELS,
  LEAD_CONFIRMATION_LABELS,
  LEAD_CONFIRMATION_TONE,
  LINE_STATUS_LABELS,
  LINE_STATUS_TONE,
  PHYSICAL_STATUS_LABELS,
  PHYSICAL_STATUS_TONE,
  REQUEST_STATUS_LABELS,
  REQUEST_STATUS_TONE,
  REQUEST_TYPE_LABELS,
} from '@/types/labels'
import type { StateVariant } from '@/types/ui'
import { errorReason, isConflictError } from '@/utils/errorCopy'
import { formatDateTime } from '@/utils/format'

/**
 * P8 调配 / 增补确认抽屉 — the drawer layer over P6. No route of its own:
 * /projects?id=:projectId&confirm=:lineId. P6 renders <ConfirmDrawer /> with no props;
 * the component reads the query itself and disappears when confirm is absent.
 */
/** The parent shows the receipt: this drawer closes (or moves to the next line) on success. */
const emit = defineEmits<{
  (event: 'decided', payload: { decision: LeadDecision; lineId: string; assetCode: string }): void
}>()

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const ui = useUiStore()

const projectId = computed(() => (typeof route.query.id === 'string' ? route.query.id : ''))
const lineId = computed(() => (typeof route.query.confirm === 'string' ? route.query.confirm : ''))
const visible = computed(() => Boolean(projectId.value && lineId.value))

const resource = useResource<{ detail: ProjectDetail; assets: AssetView[] } | null>(
  async () => {
    if (!visible.value) return null
    const [detail, assets] = await Promise.all([getProject(projectId.value), listAssets()])
    return { detail, assets }
  },
  { emptyWhen: (value) => value === null },
)

const detail = computed(() => resource.data.value?.detail ?? null)
const project = computed(() => detail.value?.project ?? null)
const loading = computed(() => resource.pending.value)
const skeleton = computed(() => resource.skeleton.value)
const loadError = computed(() => resource.error.value)
const ready = computed(() => resource.ready.value)

watch([projectId, lineId], () => {
  if (visible.value) void resource.load()
})

const pendingLines = computed<BorrowLineView[]>(() => {
  const value = resource.data.value
  if (!value) return []
  return value.detail.batches
    .flatMap((batch) => batch.lines)
    .filter((item) => item.lead_confirmation === 'pending')
})

const line = computed(
  () => pendingLines.value.find((item) => item.line_id === lineId.value) ?? null,
)
const position = computed(
  () => pendingLines.value.findIndex((item) => item.line_id === lineId.value) + 1,
)
const total = computed(() => pendingLines.value.length)

const batch = computed(() => {
  const target = line.value
  if (!target || !detail.value) return null
  return (
    detail.value.batches.find((item) =>
      item.lines.some((entry) => entry.line_id === target.line_id),
    ) ?? null
  )
})

const previousCode = computed(() => line.value?.previous_instance_id ?? '')
const previousAsset = computed<AssetView | null>(() => {
  const previous = previousCode.value
  if (!previous) return null
  return resource.data.value?.assets.find((item) => item.instance_id === previous) ?? null
})

function isFieldChanged(
  field: 'asset_code' | 'type_name' | 'category_code' | 'physical_status' | 'storage_location',
): boolean {
  if (!previousAsset.value || !line.value) return false
  return previousAsset.value[field] !== line.value.asset[field]
}

const isLead = computed(
  () => Boolean(project.value) && auth.currentUser?.user_id === project.value?.equipment_lead_id,
)
const leadName = computed(() => {
  const leadId = project.value?.equipment_lead_id
  if (!leadId) return ''
  return detail.value?.members.find((member) => member.user_id === leadId)?.display_name ?? ''
})

const errorVariant = computed<StateVariant>(() => {
  const code = loadError.value?.code
  return code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN' ? 'forbidden' : 'error'
})

const showEmptyState = computed(
  () => ui.mode === 'empty' || (!loading.value && !loadError.value && Boolean(detail.value) && !line.value),
)

const footerHint = computed(() => {
  if (showEmptyState.value || !line.value) return '没有待处理的变更；关闭后回到项目工作台'
  if (!isLead.value) return '只读：由本项目设备负责人接受或拒绝'
  const rest = total.value - position.value
  return rest > 0 ? `处理后自动跳下一条（还剩 ${rest} 条）` : '这是最后一条，处理后关闭抽屉回项目工作台'
})

const submitting = ref<LeadDecision | null>(null)
const actionError = ref<{ title: string; detail: string } | null>(null)

const open = computed({
  get: () => visible.value,
  set: (value: boolean) => {
    if (!value) closeDrawer()
  },
})

const description = computed(() => {
  if (!project.value) return '读取待确认事项…'
  const progress =
    line.value && position.value > 0
      ? `第 ${position.value} / 共 ${total.value} 条`
      : `共 ${total.value} 条待确认`
  return `${progress} · ${project.value.name}（${project.value.project_code}）`
})

/** Every other query parameter is preserved; only `confirm` is added or removed. */
function currentQuery(): Record<string, string> {
  const query: Record<string, string> = {}
  for (const [key, value] of Object.entries(route.query)) {
    if (typeof value === 'string') query[key] = value
  }
  if (projectId.value && !query.id) query.id = projectId.value
  return query
}

function closeDrawer(): void {
  const query = currentQuery()
  delete query.confirm
  void router.replace({ path: '/projects', query })
}

function goTo(nextLineId: string): void {
  void router.replace({
    path: '/projects',
    query: { ...currentQuery(), confirm: nextLineId },
  })
}

function describeError(error: ApiError): { title: string; detail: string } {
  switch (error.code) {
    case 'CONFLICT_VERSION':
      return {
        title: '清单已变更，请刷新后重新确认',
        detail: '本行清单版本已变化，本次确认未生效。关闭抽屉后重新打开即可看到最新清单。',
      }
    case 'LINE_STATE_INVALID':
      return {
        title: '该变更已处理或无需确认',
        detail: '可能已被接受 / 拒绝，或管理员撤回了调配。关闭抽屉后重新打开即可看到最新清单。',
      }
    case 'BATCH_STATE_INVALID':
      return {
        title: '该申请已不在待审批状态',
        detail: '回项目工作台查看申请最新状态；本抽屉不再提供确认操作。',
      }
    case 'FORBIDDEN':
    case 'DEMO_FORBIDDEN':
      return {
        title: '只有本项目设备负责人可以确认',
        detail: '请让本项目设备负责人' + (leadName.value ? '（' + leadName.value + '）' : '') + '登录后再打开确认抽屉。',
      }
    case 'DEMO_ERROR':
      return { title: '服务暂时不可用', detail: '请稍后重试。' }
    case 'NOT_FOUND':
      return {
        title: '变更记录不存在',
        detail: '该调配可能已被撤销；回项目工作台查看最新清单。',
      }
    default:
      return {
        title: error.message,
        detail: '重试一次；若仍失败，关闭抽屉后刷新项目工作台。',
      }
  }
}

async function decide(decision: LeadDecision): Promise<void> {
  const target = line.value
  if (!target || submitting.value !== null || !isLead.value) return
  submitting.value = decision
  actionError.value = null
  try {
    await confirmChange(target.line_id, decision, target.revision)
    emit('decided', {
      decision,
      lineId: target.line_id,
      assetCode: target.asset.asset_code,
    })
    const remaining = pendingLines.value.filter((item) => item.line_id !== target.line_id)
    const next = remaining[0]
    if (next) goTo(next.line_id)
    else closeDrawer()
  } catch (caught) {
    const error = toApiError(caught)
    actionError.value = describeError(error)
    if (isConflictError(error)) await resource.load()
  } finally {
    submitting.value = null
  }
}
</script>

<template>
  <Teleport to="body">
    <Drawer
      v-if="visible"
      v-model="open"
      title="调配确认"
      :description="description"
      width="560px"
      :data-ready="ready ? 'true' : 'false'"
      data-screen="P8"
    >
      <div
        v-if="ui.mode === 'loading' && !skeleton"
        class="confirm__waiting"
        aria-live="polite"
      >
        <span class="gf-visually-hidden">正在加载待确认变更</span>
      </div>

      <StatePanel v-else-if="ui.mode === 'loading'" variant="loading" :rows="5" compact />

      <StatePanel
        v-else-if="loadError"
        :variant="errorVariant"
        :reason="errorReason(loadError)"
        :next="
          errorVariant === 'forbidden'
            ? '请让本项目设备负责人登录后再打开确认抽屉。'
            : '重试一次；若仍失败，关闭抽屉后刷新项目工作台。'
        "
        @retry="resource.retry"
      />

      <StatePanel
        v-else-if="showEmptyState"
        variant="empty"
        :title="line ? '这条变更已处理' : '没有待你确认的变更'"
        :reason="
          line
            ? '该明细已不在「待负责人确认」状态，可能已被接受、拒绝，或管理员撤回了调配。'
            : '调配 / 增补确认与遗失关闭确认都会出现在这里。'
        "
        next="回到项目工作台查看最新清单。"
        :show-retry="false"
      />

      <div v-else-if="line" class="confirm" data-testid="confirm-body">
        <p v-if="!isLead" class="confirm__readonly" role="note">
          <AppIcon name="lock" :size="16" />
          <span>
            你不是 {{ project?.name ?? '本项目' }} 的设备负责人（{{ leadName || '未指定' }}），本抽屉为只读：
            接受 / 拒绝只能由负责人在此操作。
          </span>
        </p>

        <section class="confirm__meta" aria-label="变更概要">
          <div class="confirm__meta-row">
            <span v-if="batch" class="gf-code-chip">{{ batch.request.request_id }}</span>
            <StatusBadge
              v-if="batch"
              size="sm"
              tone="neutral"
              :label="REQUEST_TYPE_LABELS[batch.request.request_type]"
            />
            <StatusBadge
              v-if="batch"
              size="sm"
              :tone="REQUEST_STATUS_TONE[batch.request.request_status]"
              :label="REQUEST_STATUS_LABELS[batch.request.request_status]"
            />
          </div>
          <div class="confirm__meta-row">
            <StatusBadge
              size="sm"
              :tone="LINE_STATUS_TONE[line.line_status]"
              :label="LINE_STATUS_LABELS[line.line_status]"
            />
            <StatusBadge
              v-if="
                line.lead_confirmation !== 'not_applicable' &&
                !(line.line_status === 'awaiting_confirmation' && line.lead_confirmation === 'pending')
              "
              size="sm"
              :tone="LEAD_CONFIRMATION_TONE[line.lead_confirmation]"
              :label="LEAD_CONFIRMATION_LABELS[line.lead_confirmation]"
            />
            <span v-if="batch" class="confirm__time gf-mono">
              提交 {{ formatDateTime(batch.request.submitted_at) }}
            </span>
          </div>
        </section>

        <section v-if="total > 1" class="confirm__section" aria-labelledby="confirm-queue-title">
          <h3 id="confirm-queue-title" class="confirm__section-title">待确认队列（{{ total }}）</h3>
          <ul class="confirm__queue">
            <li v-for="item in pendingLines" :key="item.line_id">
              <button
                type="button"
                class="confirm__queue-item"
                :class="{ 'is-current': item.line_id === line.line_id }"
                :aria-current="item.line_id === line.line_id ? 'true' : undefined"
                @click="goTo(item.line_id)"
              >
                <span class="gf-code-chip">{{ item.asset.asset_code }}</span>
                <span class="confirm__queue-model">{{ item.asset.type_name }}</span>
              </button>
            </li>
          </ul>
        </section>

        <section class="confirm__section" aria-labelledby="confirm-compare-title">
          <h3 id="confirm-compare-title" class="confirm__section-title">新旧实例对比</h3>
          <div class="confirm__compare">
            <article class="confirm__side">
              <header class="confirm__side-head">
                <h4 class="confirm__side-title">变更前</h4>
                <span class="confirm__side-tag">原实例</span>
              </header>
              <dl v-if="previousAsset" class="confirm__facts">
                <div class="confirm__fact">
                  <dt>资产编号</dt>
                  <dd><span class="gf-code-chip">{{ previousAsset.asset_code }}</span></dd>
                </div>
                <div class="confirm__fact">
                  <dt>型号</dt>
                  <dd>{{ previousAsset.type_name }}</dd>
                </div>
                <div class="confirm__fact">
                  <dt>类别</dt>
                  <dd>{{ CATEGORY_LABELS[previousAsset.category_code] }}</dd>
                </div>
                <div class="confirm__fact">
                  <dt>物理状态</dt>
                  <dd>
                    <StatusBadge
                      size="sm"
                      :tone="PHYSICAL_STATUS_TONE[previousAsset.physical_status]"
                      :label="PHYSICAL_STATUS_LABELS[previousAsset.physical_status]"
                    />
                  </dd>
                </div>
                <div class="confirm__fact">
                  <dt>储位</dt>
                  <dd>{{ previousAsset.storage_location }}</dd>
                </div>
              </dl>
              <div v-else class="confirm__fallback">
                <span v-if="previousCode" class="gf-code-chip">{{ previousCode }}</span>
                <p class="confirm__fallback-text">
                  {{ previousCode ? '该实例档案未找到，仅保留编号。' : '本条没有历史实例记录（增补行）。' }}
                </p>
              </div>
            </article>

            <article class="confirm__side confirm__side--new">
              <header class="confirm__side-head">
                <h4 class="confirm__side-title">变更后</h4>
                <span class="confirm__side-tag confirm__side-tag--new">新实例</span>
              </header>
              <dl class="confirm__facts">
                <div class="confirm__fact" :class="{ 'is-changed': isFieldChanged('asset_code') }">
                  <dt>资产编号</dt>
                  <dd><span class="gf-code-chip">{{ line.asset.asset_code }}</span></dd>
                </div>
                <div class="confirm__fact" :class="{ 'is-changed': isFieldChanged('type_name') }">
                  <dt>型号</dt>
                  <dd>{{ line.asset.type_name }}</dd>
                </div>
                <div class="confirm__fact" :class="{ 'is-changed': isFieldChanged('category_code') }">
                  <dt>类别</dt>
                  <dd>{{ CATEGORY_LABELS[line.asset.category_code] }}</dd>
                </div>
                <div class="confirm__fact" :class="{ 'is-changed': isFieldChanged('physical_status') }">
                  <dt>物理状态</dt>
                  <dd>
                    <StatusBadge
                      size="sm"
                      :tone="PHYSICAL_STATUS_TONE[line.asset.physical_status]"
                      :label="PHYSICAL_STATUS_LABELS[line.asset.physical_status]"
                    />
                  </dd>
                </div>
                <div class="confirm__fact" :class="{ 'is-changed': isFieldChanged('storage_location') }">
                  <dt>储位</dt>
                  <dd>{{ line.asset.storage_location }}</dd>
                </div>
              </dl>
            </article>
          </div>

          <dl class="confirm__facts confirm__facts--wide">
            <div class="confirm__fact">
              <dt>计划档期</dt>
              <dd class="gf-mono">{{ line.planned_start }} → {{ line.planned_end }}（调配不改档期）</dd>
            </div>
            <div v-if="line.change_reason" class="confirm__fact">
              <dt>变更说明</dt>
              <dd>{{ line.change_reason }}</dd>
            </div>
          </dl>
        </section>

        <p class="confirm__impact">
          接受或拒绝都会使本行核查失效、回到「待核查」；申请保持「待审批」，由管理员继续协调。
          接受后新实例按原档期占用，管理员需重新核查本行。
        </p>

        <p v-if="actionError" class="confirm__error" role="alert">
          <AppIcon name="alert" :size="16" />
          <span class="confirm__error-body">
            <strong>{{ actionError.title }}</strong>
            <span>{{ actionError.detail }}</span>
          </span>
        </p>
      </div>

      <template #footer>
        <span class="gf-hint">{{ footerHint }}</span>
        <div
          v-if="line && isLead && !loadError && !showEmptyState"
          class="confirm__foot-actions"
        >
          <button
            type="button"
            class="gf-btn gf-btn--sm"
            data-testid="confirm-reject"
            :disabled="submitting !== null || loading"
            @click="decide('rejected')"
          >
            {{ submitting === 'rejected' ? '提交中…' : '拒绝' }}
          </button>
          <button
            type="button"
            class="gf-btn gf-btn--sm gf-btn--primary"
            data-testid="confirm-accept"
            :disabled="submitting !== null || loading"
            @click="decide('accepted')"
          >
            {{ submitting === 'accepted' ? '提交中…' : '接受' }}
          </button>
        </div>
        <button v-else type="button" class="gf-btn gf-btn--sm" @click="closeDrawer">关闭</button>
      </template>
    </Drawer>
  </Teleport>
</template>

<style scoped>
.confirm {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
}

.confirm__waiting {
  min-height: 180px;
}

.confirm__readonly {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
  font-size: var(--gf-text-micro);
  line-height: 1.5;
}

.confirm__meta {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding-bottom: var(--gf-space-md);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.confirm__meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.confirm__time {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.confirm__section {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.confirm__section-title {
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  color: var(--gf-color-ink-secondary);
}

.confirm__queue {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
}

.confirm__queue-item {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  width: 100%;
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
  text-align: left;
}

.confirm__queue-item:hover {
  background-color: var(--gf-color-surface-soft);
}

.confirm__queue-item.is-current {
  border-color: var(--gf-color-primary);
  background-color: var(--gf-color-primary-subtle);
}

.confirm__queue-model {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.confirm__compare {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: var(--gf-space-md);
}

.confirm__side {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
}

.confirm__side--new {
  border-color: var(--gf-color-hairline-strong);
  background-color: var(--gf-color-surface-soft);
}

.confirm__side-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.confirm__side-title {
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-semibold);
}

.confirm__side-tag {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
  background-color: var(--gf-color-neutral-bg);
  border-radius: var(--gf-radius-xs);
  padding: 1px 5px;
}

.confirm__side-tag--new {
  color: var(--gf-color-primary-ink);
  background-color: var(--gf-color-primary-subtle);
}

.confirm__facts {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  margin: 0;
}

.confirm__facts--wide {
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.confirm__fact {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.confirm__fact dt {
  flex: none;
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.confirm__fact dd {
  margin: 0;
  text-align: right;
  overflow-wrap: anywhere;
}

.confirm__fact.is-changed {
  padding: 2px 6px;
  margin: -2px -6px;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-primary-subtle);
}

.confirm__fact.is-changed dd {
  color: var(--gf-color-primary-ink);
  font-weight: var(--gf-weight-semibold);
}

.confirm__fact.is-changed .gf-code-chip {
  border-color: var(--gf-color-primary);
  background-color: var(--gf-color-surface);
  color: var(--gf-color-primary-ink);
  font-weight: var(--gf-weight-semibold);
}

.confirm__fallback {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  align-items: flex-start;
}

.confirm__fallback-text {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.confirm__impact {
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  line-height: 1.5;
}

.confirm__error {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.confirm__error-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: var(--gf-text-micro);
}

.confirm__error-body strong {
  font-size: var(--gf-text-body);
}

.confirm__foot-actions {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
}

@media (max-width: 600px) {
  .confirm__compare {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
