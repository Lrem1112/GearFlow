<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import Drawer from '@/components/Drawer.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import ActionDialog from '@/components/review/ActionDialog.vue'
import TaskProjectSwitcher from '@/components/operations/TaskProjectSwitcher.vue'
import ReallocateDrawer from '@/components/review/ReallocateDrawer.vue'
import ReviewGateAside from '@/components/review/ReviewGateAside.vue'
import ReviewTable from '@/components/review/ReviewTable.vue'
import {
  approveBatch,
  batchReview,
  cancelLine,
  clearReview,
  getProject,
  listAssets,
  recordReview,
  rejectBatch,
  requestChange,
  toApiError,
} from '@/api'
import type { ApiError } from '@/api'
import { useResource } from '@/composables/useResource'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type {
  AssetView,
  Batch,
  BorrowLineView,
  ProjectDetail,
} from '@/types/entities'
import {
  PROJECT_STATUS_LABELS,
  PROJECT_STATUS_TONE,
  REQUEST_STATUS_LABELS,
  REQUEST_STATUS_TONE,
  REQUEST_TYPE_LABELS,
} from '@/types/labels'
import type { Tone } from '@/types/labels'
import type { StateVariant } from '@/types/ui'
import { errorReason, isConflictError } from '@/utils/errorCopy'
import { formatDateRangeCompact, formatDateTime } from '@/utils/format'

interface Feedback {
  tone: 'success' | 'danger' | 'info'
  title: string
  detail: string
  linkTo?: string
  linkLabel?: string
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const ui = useUiStore()

const projectId = computed(() =>
  typeof route.query.project === 'string' ? route.query.project : '',
)
const missingProject = computed(() => !projectId.value)

const assets = ref<AssetView[]>([])

const resource = useResource<ProjectDetail | null>(
  async () => {
    if (!projectId.value) return null
    const [detail, list] = await Promise.all([getProject(projectId.value), listAssets()])
    assets.value = list
    return detail
  },
  { emptyWhen: (value) => value === null || value.batches.length === 0 },
)

const detail = computed(() => resource.data.value)
const project = computed(() => detail.value?.project ?? null)
const loading = computed(() => resource.pending.value)
const skeleton = computed(() => resource.skeleton.value)
const loadError = computed(() => resource.error.value)
const ready = computed(() => resource.ready.value)
const empty = computed(() => resource.empty.value)

const descExpanded = ref(false)
const descEl = ref<HTMLElement | null>(null)
const descOverflow = ref(false)
let descObserver: ResizeObserver | null = null

function measureDescOverflow(): void {
  const el = descEl.value
  if (!el || descExpanded.value) return
  descOverflow.value = el.scrollWidth > el.clientWidth + 1
}

watch(
  descEl,
  (el) => {
    descObserver?.disconnect()
    descObserver = null
    if (!el) {
      descOverflow.value = false
      return
    }
    if (typeof ResizeObserver !== 'undefined') {
      descObserver = new ResizeObserver(() => measureDescOverflow())
      descObserver.observe(el)
    }
    void nextTick().then(measureDescOverflow)
  },
  { flush: 'post' },
)

watch(
  [() => project.value?.description, descExpanded],
  async () => {
    if (descExpanded.value) return
    await nextTick()
    measureDescOverflow()
  },
  { flush: 'post' },
)

onBeforeUnmount(() => {
  descObserver?.disconnect()
  descObserver = null
})

watch(projectId, (next, previous) => {
  if (next === previous) return
  feedback.value = null
  descExpanded.value = false
  descOverflow.value = false
  void resource.load()
})

const batches = computed<Batch[]>(() => detail.value?.batches ?? [])

const pendingBatch = computed<Batch | null>(
  () => batches.value.find((batch) => batch.request.request_status === 'pending_approval') ?? null,
)
const pendingReviewDone = computed(() => pendingBatch.value?.review_done ?? 0)
const pendingReviewTotal = computed(() => pendingBatch.value?.review_total ?? 0)
const projectTotal = computed(() =>
  batches.value.reduce((total, batch) => total + batch.lines.length, 0),
)
const memberNames = computed(
  () => detail.value?.members.map((member) => member.display_name).join('、') ?? '',
)
/** 申请时间 = the project's earliest submitted request. */
const appliedAt = computed(() => {
  const stamps = batches.value
    .map((batch) => batch.request.submitted_at)
    .filter((value): value is string => Boolean(value))
  if (stamps.length === 0) return '—'
  return formatDateTime(stamps.reduce((first, value) => (value < first ? value : first)))
})

const requestBadge = computed<{ tone: Tone; label: string } | null>(() => {
  const batch = pendingBatch.value ?? batches.value[0] ?? null
  if (!batch) return null
  return {
    tone: REQUEST_STATUS_TONE[batch.request.request_status],
    label: `申请 · ${REQUEST_STATUS_LABELS[batch.request.request_status]} · ${
      REQUEST_TYPE_LABELS[batch.request.request_type]
    }`,
  }
})

const leadName = computed(() => {
  const leadId = project.value?.equipment_lead_id
  if (!leadId) return ''
  return detail.value?.members.find((member) => member.user_id === leadId)?.display_name ?? ''
})

/** BR-10: the approver must not be the project's equipment lead. */
const avoidance = computed(
  () => Boolean(project.value) && auth.currentUser?.user_id === project.value?.equipment_lead_id,
)

const blocking = computed(
  () => pendingBatch.value?.gate.items.filter((item) => !item.ok) ?? [],
)
const gateOk = computed(() => pendingBatch.value?.gate.ok ?? false)

const approveDisabledReason = computed(() => {
  if (!pendingBatch.value) return '当前没有待审批次'
  if (avoidance.value) return '你是本项目设备负责人，不能审批本项目'
  if (blocking.value.length === 0) return ''
  return blocking.value.map((item) => item.detail).join('；')
})
const canApprove = computed(
  () => Boolean(pendingBatch.value) && !avoidance.value && gateOk.value,
)

const batchReviewTargets = computed<BorrowLineView[]>(
  () =>
    pendingBatch.value?.lines.filter(
      (line) =>
        line.line_status !== 'cancelled' &&
        line.review_result === 'unreviewed' &&
        (line.lead_confirmation === 'not_applicable' || line.lead_confirmation === 'accepted'),
    ) ?? [],
)
const batchReviewDisabledReason = computed(() => {
  if (!pendingBatch.value) return '当前没有待审批次'
  if (batchReviewTargets.value.length === 0) {
    return '本批没有「核查结果 = 未核查」且无需待确认的明细行'
  }
  return ''
})

const feedback = ref<Feedback | null>(null)
const busy = ref<'approve' | 'reject' | 'batch-review' | 'reallocate' | 'cancel' | null>(null)
const busyLine = ref<string | null>(null)

/**
 * The gate aside is a decision aid, not part of the table. Below 1600px the table
 * keeps the full content width and the diagnostics open in a right drawer on
 * request (DESIGN §Layout: compact desktop folds the right column into a drawer).
 * At 1600px and up both columns fit side by side, so the aside starts open.
 */
const wide = ref(false)
const gateOpen = ref(false)
const gateDrawerOpen = ref(false)
let wideMedia: MediaQueryList | null = null

function syncWide(event?: MediaQueryListEvent): void {
  wide.value = event ? event.matches : Boolean(wideMedia?.matches)
}

onMounted(() => {
  if (typeof window.matchMedia !== 'function') return
  wideMedia = window.matchMedia('(min-width: 1600px)')
  syncWide()
  if (wide.value) gateOpen.value = true
  wideMedia.addEventListener('change', syncWide)
})

onBeforeUnmount(() => {
  wideMedia?.removeEventListener('change', syncWide)
})

function toggleGate(): void {
  if (wide.value) {
    gateOpen.value = !gateOpen.value
    return
  }
  gateDrawerOpen.value = true
}

const batchReviewOpen = ref(false)
const rejectOpen = ref(false)
const rejectReason = ref('')
const rejectError = ref('')
const cancelTarget = ref<BorrowLineView | null>(null)
const reallocateOpen = ref(false)
const reallocateTarget = ref<BorrowLineView | null>(null)

const reallocateCandidates = computed<AssetView[]>(() => {
  const line = reallocateTarget.value
  if (!line) return []
  return assets.value.filter(
    (asset) =>
      asset.instance_id !== line.instance_id &&
      asset.category_code === line.asset.category_code &&
      asset.physical_status === 'available',
  )
})

const errorVariant = computed<StateVariant>(() => {
  const code = loadError.value?.code
  return code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN' ? 'forbidden' : 'error'
})

const errorNext = computed(() => {
  const code = loadError.value?.code
  if (code === 'NOT_FOUND') {
    return '确认项目编号是否存在，或回到总览重新选择项目。'
  }
  if (errorVariant.value === 'forbidden') {
    return '该页仅设备库管理员可访问；请使用设备库管理员账号登录。'
  }
  return '重试一次；若仍失败，请稍后再试或联系系统管理员。'
})

const showEmpty = computed(() => ui.mode === 'empty' || (empty.value && !loading.value))

function describeError(error: ApiError): Feedback {
  switch (error.code) {
    case 'CONFLICT_VERSION':
      return {
        tone: 'danger',
        title: `清单已变更${error.currentVersion ? `（当前最新 v${error.currentVersion}）` : ''}，已自动刷新`,
        detail:
          '本批清单版本已变化，本次操作未生效。已拉取最新清单，请核对后再操作。',
      }
    case 'GATE_REVIEW_INCOMPLETE':
    case 'GATE_CONFIRMATION_PENDING':
    case 'GATE_AVAILABILITY':
      return {
        tone: 'danger',
        title: '门禁未通过，无法批准',
        detail: `${error.message}。按右栏「门禁诊断」补齐后重试。`,
      }
    case 'BATCH_STATE_INVALID':
      return {
        tone: 'danger',
        title: '批次状态已变化，已自动刷新',
        detail: `${error.message}。已同步最新状态。`,
      }
    case 'LINE_STATE_INVALID':
      return {
        tone: 'danger',
        title: '明细状态已变化，已自动刷新',
        detail: `${error.message}。已同步最新状态。`,
      }
    case 'REASON_REQUIRED':
      return {
        tone: 'danger',
        title: '驳回理由不能为空',
        detail: '写明不满足的门禁或协调结论，负责人据此重开原单。',
      }
    case 'FORBIDDEN':
    case 'DEMO_FORBIDDEN':
      return {
        tone: 'danger',
        title: '当前身份无权执行该操作',
        detail: '该操作仅设备库管理员可执行；审批人回避时由其他设备库管理员终审。',
      }
    case 'DEMO_ERROR':
      return {
        tone: 'danger',
        title: '操作未完成',
        detail: '服务暂时不可用；请稍后重试。',
      }
    case 'AUTH_REQUIRED':
      return { tone: 'danger', title: '登录已失效', detail: '重新登录后再试。' }
    default:
      return {
        tone: 'danger',
        title: error.message,
        detail: '重试一次；若仍失败，点「刷新」查看最新数据。',
      }
  }
}

async function reload(): Promise<void> {
  await resource.load()
}

async function syncConflictState(error: ApiError): Promise<void> {
  if (
    error.latestState &&
    typeof error.latestState === 'object' &&
    'request' in error.latestState &&
    resource.data.value
  ) {
    const incoming = error.latestState as Batch
    const updatedBatches = resource.data.value.batches.map((b) =>
      b.request.request_id === incoming.request.request_id ? incoming : b,
    )
    resource.data.value = { ...resource.data.value, batches: updatedBatches }
  }
  await reload()
}

async function onReview(line: BorrowLineView): Promise<void> {
  if (busyLine.value !== null) return
  busyLine.value = line.line_id
  try {
    await recordReview(line.line_id, line.revision)
    feedback.value = {
      tone: 'success',
      title: `${line.asset.asset_code} 核查通过`,
      detail: '只记录核查结果：不产生批准、不生成预约、不改变明细状态。',
    }
    await reload()
  } catch (caught) {
    const error = toApiError(caught)
    feedback.value = describeError(error)
    if (isConflictError(error)) await syncConflictState(error)
  } finally {
    busyLine.value = null
  }
}

async function onClear(line: BorrowLineView): Promise<void> {
  if (busyLine.value !== null) return
  busyLine.value = line.line_id
  try {
    await clearReview(line.line_id, line.revision)
    feedback.value = {
      tone: 'info',
      title: `已取消 ${line.asset.asset_code} 的核查`,
      detail: '本行回到「未核查」；对应门禁重新锁定，可再次核查。',
    }
    await reload()
  } catch (caught) {
    const error = toApiError(caught)
    feedback.value = describeError(error)
    if (isConflictError(error)) await syncConflictState(error)
  } finally {
    busyLine.value = null
  }
}

function openBatchReview(): void {
  if (batchReviewDisabledReason.value) return
  batchReviewOpen.value = true
}

async function confirmBatchReview(): Promise<void> {
  const batch = pendingBatch.value
  if (!batch || busy.value !== null) return
  busy.value = 'batch-review'
  try {
    const result = await batchReview(batch.request.request_id, batch.request.version)
    feedback.value = {
      tone: 'success',
      title: result.affected > 0 ? `已核查 ${result.affected} 行` : '没有可核查的行',
      detail:
        '本次只记录核查结果；需要撤销时可在表格里逐行「取消核查」。不产生批准、不生成预约。',
    }
    batchReviewOpen.value = false
    await reload()
  } catch (caught) {
    const error = toApiError(caught)
    feedback.value = describeError(error)
    if (isConflictError(error)) {
      batchReviewOpen.value = false
      await syncConflictState(error)
    }
  } finally {
    busy.value = null
  }
}

async function approve(): Promise<void> {
  const batch = pendingBatch.value
  if (!batch || busy.value !== null || !canApprove.value) return
  busy.value = 'approve'
  feedback.value = null
  try {
    await approveBatch(batch.request.request_id, batch.request.version)
    feedback.value = {
      tone: 'success',
      title: `已批准 ${batch.request.request_id}`,
      detail: '本批明细转「待出库」，对应档期已占用；追加批次不改变项目状态。',
      linkTo: '/admin/handover?project=' + encodeURIComponent(projectId.value),
      linkLabel: '去交接台',
    }
    await reload()
  } catch (caught) {
    const error = toApiError(caught)
    feedback.value = describeError(error)
    if (
      isConflictError(error) ||
      error.code === 'GATE_REVIEW_INCOMPLETE' ||
      error.code === 'GATE_CONFIRMATION_PENDING' ||
      error.code === 'GATE_AVAILABILITY'
    ) {
      await syncConflictState(error)
    }
  } finally {
    busy.value = null
  }
}

function openReject(): void {
  rejectReason.value = ''
  rejectError.value = ''
  rejectOpen.value = true
}

async function confirmReject(): Promise<void> {
  const batch = pendingBatch.value
  if (!batch || busy.value !== null) return
  const reason = rejectReason.value.trim()
  if (!reason) {
    rejectError.value = '驳回必须填写理由：写明不满足的门禁或协调结论。'
    return
  }
  busy.value = 'reject'
  rejectError.value = ''
  try {
    await rejectBatch(batch.request.request_id, reason, batch.request.version)
    feedback.value = {
      tone: 'success',
      title: `已驳回 ${batch.request.request_id}`,
      detail: '本批转「已驳回」；负责人可重开原单（REQ 编号不变），其他已批准批次不受影响。',
    }
    rejectOpen.value = false
    await reload()
  } catch (caught) {
    const error = toApiError(caught)
    if (error.code === 'REASON_REQUIRED') rejectError.value = error.message
    else {
      feedback.value = describeError(error)
      rejectOpen.value = false
      if (isConflictError(error)) await syncConflictState(error)
    }
  } finally {
    busy.value = null
  }
}

function openCancel(line: BorrowLineView): void {
  cancelTarget.value = line
}

async function confirmCancel(): Promise<void> {
  const line = cancelTarget.value
  if (!line || busy.value !== null) return
  busy.value = 'cancel'
  try {
    await cancelLine(line.line_id, line.revision)
    feedback.value = {
      tone: 'success',
      title: `已取消 ${line.asset.asset_code}`,
      detail: '该明细转「已取消」并释放占用；已出库设备不受影响，仍需归还验收。',
    }
    cancelTarget.value = null
    await reload()
  } catch (caught) {
    const error = toApiError(caught)
    feedback.value = describeError(error)
    cancelTarget.value = null
    if (isConflictError(error)) await syncConflictState(error)
  } finally {
    busy.value = null
  }
}

function openReallocate(line: BorrowLineView): void {
  reallocateTarget.value = line
  reallocateOpen.value = true
}

async function onReallocateSelect(instanceId: string): Promise<void> {
  const line = reallocateTarget.value
  if (!line || busy.value !== null) return
  busy.value = 'reallocate'
  try {
    await requestChange(line.line_id, instanceId, line.revision)
    reallocateOpen.value = false
    await router.push({
      path: '/projects',
      query: { id: projectId.value, confirm: line.line_id },
    })
  } catch (caught) {
    const error = toApiError(caught)
    feedback.value = describeError(error)
    if (isConflictError(error)) {
      reallocateOpen.value = false
      await syncConflictState(error)
    }
  } finally {
    busy.value = null
  }
}
</script>

<template>
  <div class="gf-page review" :data-ready="ready ? 'true' : 'false'" data-screen="P3">
    <TaskProjectSwitcher
      kind="review"
      :current-id="projectId"
      :current-label="project ? `${project.project_code} ${project.name}` : ''"
      :refresh-key="detail"
    />
    <header class="review__head">
      <div class="review__head-main">
        <div class="review__title-row">
          <h1 class="gf-display review__title">{{ project?.name ?? '项目审批' }}</h1>
          <span v-if="project" class="gf-code-chip">{{ project.project_code }}</span>
        </div>

        <div v-if="project" class="review__badges">
          <StatusBadge
            dot
            :tone="PROJECT_STATUS_TONE[project.project_status]"
            :label="`项目 · ${PROJECT_STATUS_LABELS[project.project_status]}`"
          />
          <StatusBadge v-if="requestBadge" dot :tone="requestBadge.tone" :label="requestBadge.label" />
          <span v-if="leadName" class="review__lead">设备负责人 {{ leadName }}</span>
        </div>

        <dl v-if="project" class="review__counters">
          <div class="review__counter">
            <dt>本批核查</dt>
            <dd v-if="pendingBatch">
              <strong class="gf-num">{{ pendingReviewDone }}</strong>
              <span class="review__counter-sep">/</span>
              <span class="gf-num">{{ pendingReviewTotal }}</span>
            </dd>
            <dd v-else class="review__counter-empty">—</dd>
          </div>
          <div class="review__counter">
            <dt>项目累计</dt>
            <dd><strong class="gf-num">{{ projectTotal }}</strong> 件</dd>
          </div>
        </dl>

      </div>

      <div v-if="project" class="review__head-actions">
        <button
          type="button"
          class="gf-btn gf-btn--sm"
          aria-label="刷新清单"
          title="刷新清单"
          :disabled="loading"
          @click="reload"
        >
          <AppIcon name="reset" :size="14" />
          刷新
        </button>
        <button
          type="button"
          class="gf-btn gf-btn--sm review__gate-toggle"
          :aria-expanded="wide ? gateOpen : gateDrawerOpen"
          :aria-controls="wide ? 'review-gate' : undefined"
          data-testid="review-gate-toggle"
          @click="toggleGate"
        >
          门禁诊断
          <span
            v-if="pendingBatch"
            class="review__gate-state"
            :class="gateOk ? 'is-ok' : 'is-blocked'"
          >
            {{ gateOk ? '已通过' : `${blocking.length} 项未过` }}
          </span>
        </button>

        <template v-if="pendingBatch">
          <template v-if="!avoidance">
            <button
              type="button"
              class="gf-btn gf-btn--sm review__action-desktop"
              :class="{ 'gf-btn--primary': !canApprove && batchReviewTargets.length > 0 }"
              data-testid="review-batch-review"
              :disabled="batchReviewTargets.length === 0 || busy !== null || loading"
              :title="batchReviewDisabledReason"
              @click="openBatchReview"
            >
              一键全数核查合格（{{ batchReviewTargets.length }}）
            </button>
            <button
              type="button"
              class="gf-btn gf-btn--sm gf-btn--danger-outline review__action-desktop"
              data-testid="review-reject"
              :disabled="busy !== null || loading"
              @click="openReject"
            >
              驳回本批…
            </button>
            <button
              type="button"
              class="gf-btn gf-btn--sm review__action-desktop"
              :class="{ 'gf-btn--primary': canApprove }"
              data-testid="review-approve"
              :disabled="!canApprove || busy !== null || loading"
              :title="approveDisabledReason"
              @click="approve"
            >
              {{ busy === 'approve' ? '批准中…' : '批准本批' }}
            </button>
          </template>
        </template>
      </div>
    </header>

    <div
      v-if="avoidance && pendingBatch"
      class="review__bar review__bar--warning"
      role="note"
      data-testid="review-avoidance"
    >
      <AppIcon name="shield" :size="16" />
      <div>
        <p class="review__bar-title">你是本项目设备负责人，不能审批本项目</p>
        <p class="review__bar-text">
          审批人回避：作为本项目设备负责人，你不能对本批进行核查、调配、驳回或批准，请把本批转交给其他设备库管理员处理。
        </p>
      </div>
    </div>

    <p
      v-if="feedback"
      class="review__feedback"
      :class="`review__feedback--${feedback.tone}`"
      :role="feedback.tone === 'danger' ? 'alert' : 'status'"
      data-testid="review-feedback"
    >
      <AppIcon
        :name="feedback.tone === 'danger' ? 'alert' : feedback.tone === 'success' ? 'check' : 'info'"
        :size="16"
      />
      <span class="review__feedback-body">
        <strong>{{ feedback.title }}</strong>
        <span>{{ feedback.detail }}</span>
      </span>
      <RouterLink
        v-if="feedback.linkTo"
        class="gf-btn gf-btn--sm review__feedback-link"
        :to="feedback.linkTo"
        data-testid="review-feedback-link"
      >
        {{ feedback.linkLabel ?? '查看' }}
        <AppIcon name="arrow-right" :size="14" />
      </RouterLink>
    </p>

    <div v-if="missingProject" class="review__state">
      <StatePanel
        variant="empty"
        title="没有指定项目"
        reason="本页按项目查看批次，需要先选定一个项目。"
        next="从总览的「待审批」进入，或在项目工作台选择项目后再打开审批。"
        :show-retry="false"
      />
      <RouterLink class="gf-btn review__state-link" to="/admin/dashboard">回到总览</RouterLink>
    </div>

    <div
      v-else-if="ui.mode === 'loading' && !skeleton"
      class="review__waiting"
      aria-live="polite"
    >
      <span class="gf-visually-hidden">正在加载设备清单</span>
    </div>

    <StatePanel v-else-if="ui.mode === 'loading'" variant="loading" :rows="7" />

    <StatePanel
      v-else-if="loadError"
      :variant="errorVariant"
      :reason="errorReason(loadError)"
      :next="errorNext"
      @retry="resource.retry"
    />

    <StatePanel
      v-else-if="showEmpty"
      variant="empty"
      title="当前项目还没有批次"
      reason="这个项目下还没有借用申请，因此没有批次可核查。"
      next="先到项目工作台新建立项并提交清单，或从总览的待审批事项进入。"
      :show-retry="false"
    />

    <div v-else class="review__body">
      <section v-if="project" class="review-meta" aria-label="项目基本信息">
        <div class="review-meta__items">
          <span class="review-meta__item">
            <span class="review-meta__label">档期</span>
            <span class="gf-mono">{{ formatDateRangeCompact(project.planned_start, project.planned_end) }}</span>
          </span>
          <span class="review-meta__sep" aria-hidden="true">·</span>
          <span class="review-meta__item" :title="memberNames">
            <span class="review-meta__label">成员</span>
            <span class="gf-num">{{ detail?.members.length ?? 0 }} 人</span>
          </span>
          <span class="review-meta__sep" aria-hidden="true">·</span>
          <span class="review-meta__item">
            <span class="review-meta__label">申请时间</span>
            <span class="gf-mono">{{ appliedAt }}</span>
          </span>
          <template v-if="project.description">
            <span class="review-meta__sep" aria-hidden="true">·</span>
            <span
              ref="descEl"
              class="review-meta__desc"
              :class="{ 'is-expanded': descExpanded }"
              :title="project.description"
            >
              {{ project.description }}
            </span>
            <button
              v-if="descExpanded || descOverflow"
              type="button"
              class="review-meta__toggle"
              data-testid="review-desc-toggle"
              :aria-expanded="descExpanded"
              @click="descExpanded = !descExpanded"
            >
              {{ descExpanded ? '收起' : '展开介绍' }}
            </button>
          </template>
        </div>
      </section>

      <div class="review__grid" :class="{ 'is-single': !gateOpen }">
        <div class="review__main">
          <header class="review__table-head">
            <h2 class="gf-section-title">设备清单</h2>
            <span class="review__table-meta">
              共 <span class="gf-num">{{ batches.length }}</span> 个批次
            </span>
          </header>
          <ReviewTable
            :batches="batches"
            :pending-id="pendingBatch?.request.request_id ?? null"
            :busy-line-id="busyLine"
            :actions-disabled="loading || avoidance"
            :avoidance="avoidance"
            @review="onReview"
            @clear="onClear"
            @reallocate="openReallocate"
            @cancel-line="openCancel"
          />
        </div>

        <div v-if="wide && gateOpen" id="review-gate" class="review__aside">
          <ReviewGateAside
            :batch="pendingBatch"
            :avoidance="avoidance && Boolean(pendingBatch)"
            :project-code="project?.project_code ?? ''"
            :project-id="projectId"
          />
        </div>
      </div>
    </div>

    <ActionDialog
      v-model="batchReviewOpen"
      title="一键全数核查合格？"
      description="只对「核查结果 = 未核查」且「负责人确认 = 不适用」的行生效；执行前请确认影响范围。"
      confirm-label="核查这些行"
      :busy="busy === 'batch-review'"
      @confirm="confirmBatchReview"
    >
      <p class="review__dialog-text">
        将影响 <strong class="gf-num">{{ batchReviewTargets.length }}</strong> 行：
      </p>
      <ul class="review__dialog-list">
        <li v-for="line in batchReviewTargets" :key="line.line_id" class="review__dialog-item">
          <span class="gf-code-chip">{{ line.asset.asset_code }}</span>
          <span>{{ line.asset.type_name }}</span>
        </li>
      </ul>
      <p class="review__dialog-note">
        只记录核查结果：不产生批准、不生成预约、不改变明细状态，也不绕过任何门禁。执行后仍可逐行「取消核查」。
      </p>
    </ActionDialog>

    <ActionDialog
      v-model="rejectOpen"
      title="驳回本批"
      description="驳回只作用于本次待审批批次；负责人在项目工作台「修改后重提」后继续编辑，其他已批准批次不受影响。"
      confirm-label="确认驳回"
      tone="danger"
      :busy="busy === 'reject'"
      @confirm="confirmReject"
    >
      <div class="gf-field">
        <label class="gf-label" for="review-reject-reason">驳回理由（必填）</label>
        <textarea
          id="review-reject-reason"
          v-model="rejectReason"
          class="gf-textarea"
          rows="4"
          placeholder="写明不满足的门禁或协调结论，例如：LGT-0002 与 PRJ-0002 档期重叠，请改期或换实例后重提。"
        />
        <p v-if="rejectError" class="gf-invalid" role="alert">{{ rejectError }}</p>
      </div>
    </ActionDialog>

    <ActionDialog
      :model-value="cancelTarget !== null"
      title="取消预约明细？"
      :description="
        cancelTarget
          ? `${cancelTarget.asset.asset_code} · ${cancelTarget.asset.type_name} · 档期 ${cancelTarget.planned_start} → ${cancelTarget.planned_end}`
          : ''
      "
      confirm-label="取消预约"
      tone="danger"
      :busy="busy === 'cancel'"
      @update:model-value="cancelTarget = null"
      @confirm="confirmCancel"
    >
      <p class="review__dialog-text">
        该明细将转「已取消」并释放占用；已出库设备不能取消，需走归还或遗失流程。
      </p>
    </ActionDialog>

    <ReallocateDrawer
      v-model="reallocateOpen"
      :line="reallocateTarget"
      :candidates="reallocateCandidates"
      :busy="busy === 'reallocate'"
      @select="onReallocateSelect"
    />

    <Drawer
      v-if="!wide"
      v-model="gateDrawerOpen"
      title="审批门禁"
      description="三条门禁与清单版本一致后才可批准；逐件核查只记录核查结果。"
      width="480px"
    >
      <ReviewGateAside
        :batch="pendingBatch"
        :avoidance="avoidance && Boolean(pendingBatch)"
        :project-code="project?.project_code ?? ''"
        :project-id="projectId"
      />
    </Drawer>
  </div>
</template>

<style scoped>
.review__head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-lg);
  padding-bottom: var(--gf-space-lg);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  margin-bottom: var(--gf-space-lg);
}

.review__head-main {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  min-width: 0;
}

.review__title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.review__title {
  overflow-wrap: anywhere;
}

.review__badges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.review__lead {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.review__counters {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gf-space-xl);
  margin: var(--gf-space-xs) 0 0;
}

.review__counter dt {
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-medium);
  letter-spacing: var(--gf-tracking-badge);
  color: var(--gf-color-ink-secondary);
}

.review__counter dd {
  display: flex;
  align-items: baseline;
  gap: 2px;
  margin: 2px 0 0;
  font-size: var(--gf-text-title);
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink);
}

.review__counter-sep {
  color: var(--gf-color-ink-muted);
}

.review__counter-empty {
  color: var(--gf-color-ink-muted);
}

.review__head-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.review__bar {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  margin-bottom: var(--gf-space-md);
  font-size: var(--gf-text-micro);
  line-height: 1.5;
}

.review__bar--warning {
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.review__bar-title {
  font-weight: var(--gf-weight-semibold);
}

.review__bar-text {
  margin-top: 2px;
}

.review__feedback {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  margin-bottom: var(--gf-space-md);
}

.review__feedback--success {
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success-ink);
}

.review__feedback--danger {
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.review__feedback--info {
  background-color: var(--gf-color-info-bg);
  color: var(--gf-color-info);
}

.review__feedback-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: var(--gf-text-micro);
}

.review__feedback-body strong {
  font-size: var(--gf-text-body);
}

.review__feedback-link {
  flex: none;
  margin-left: auto;
  align-self: center;
}

.review__gate-toggle {
  gap: var(--gf-space-xs);
}

.review__gate-state {
  padding: 1px 6px;
  border-radius: var(--gf-radius-xs);
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  line-height: var(--gf-leading-badge);
}

.review__gate-state.is-ok {
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success-ink);
}

.review__gate-state.is-blocked {
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

/* Narrow desktop: one full-width table column; the gate aside opens below it on
   request. Two columns return only when the viewport can hold both without
   squeezing the table (>=1600). */
.review__grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--gf-space-xl);
  align-items: start;
}

.review__main {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  min-width: 0;
}

.review__table-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.review__table-meta {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

/* Project facts sit above the table so the list is read in context. */
.review__body {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.review-meta {
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
}

.review-meta__items {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--gf-space-xs) var(--gf-space-sm);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
}

.review-meta__item {
  display: inline-flex;
  align-items: baseline;
  gap: var(--gf-space-xs);
  white-space: nowrap;
}

.review-meta__label {
  color: var(--gf-color-ink-secondary);
}

.review-meta__sep {
  color: var(--gf-color-hairline-strong);
}

.review-meta__desc {
  flex: 1 1 220px;
  min-width: 0;
  overflow: hidden;
  color: var(--gf-color-ink-secondary);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.review-meta__desc.is-expanded {
  flex-basis: 100%;
  white-space: normal;
  overflow: visible;
  color: var(--gf-color-ink);
}

.review-meta__toggle {
  flex: none;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--gf-color-primary-ink);
  font-size: var(--gf-text-micro);
  text-decoration: underline;
}

.review__aside {
  min-width: 0;
}

@media (min-width: 1600px) {
  .review__grid {
    grid-template-columns: minmax(0, 2.2fr) minmax(300px, 1fr);
  }

  .review__grid.is-single {
    grid-template-columns: minmax(0, 1fr);
  }
}

.review__state {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--gf-space-md);
}

.review__state-link {
  align-self: flex-start;
}

.review__waiting {
  min-height: 220px;
}

.review__dialog-text {
  color: var(--gf-color-ink);
}

.review__dialog-list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  max-height: 220px;
  overflow: auto;
  overscroll-behavior: contain;
}

.review__dialog-item {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.review__dialog-note {
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

@media (max-width: 1023px) {
  .review__action-desktop {
    display: none;
  }
}

@media (max-width: 768px) {
  .review__counters {
    gap: var(--gf-space-lg);
  }

  .review__head-actions {
    width: 100%;
  }
}
</style>
