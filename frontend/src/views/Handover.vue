<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import AccessoryTip from '@/components/AccessoryTip.vue'
import AppIcon from '@/components/AppIcon.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import DifferenceNote from '@/components/operations/DifferenceNote.vue'
import EvidenceUploader from '@/components/operations/EvidenceUploader.vue'
import OperationHeader from '@/components/operations/OperationHeader.vue'
import TaskProjectSwitcher from '@/components/operations/TaskProjectSwitcher.vue'
import { useFieldFocus } from '@/components/operations/useFieldFocus'
import { useNarrow } from '@/components/operations/useNarrow'
import ActionDialog from '@/components/review/ActionDialog.vue'
import { checkout, emergencySwap, getProject, listAssets, toApiError } from '@/api'
import type { ApiError } from '@/api'
import { useResource } from '@/composables/useResource'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type {
  AssetView,
  Batch,
  BorrowLineView,
  Evidence,
  ProjectDetail,
  RequestStatus,
  RequestType,
} from '@/types/entities'
import type { StateVariant } from '@/types/ui'
import { isConflictError } from '@/utils/errorCopy'
import { formatDateRangeCompact } from '@/utils/format'
import {
  LINE_STATUS_LABELS,
  LINE_STATUS_TONE,
  PHYSICAL_STATUS_LABELS,
  PROJECT_STATUS_LABELS,
  PROJECT_STATUS_TONE,
  REQUEST_STATUS_LABELS,
  REQUEST_STATUS_TONE,
  REQUEST_TYPE_LABELS,
  RESERVATION_STATUS_LABELS,
} from '@/types/labels'

/* P9 · 出库交接工作台（05 A.11）
 * 库管主操作、负责人整屏只读；还库接收已并入 P4 归还验收。
 * 所有写操作走 @/api，成功后重新读取项目详情。 */

interface LineEntry {
  line: BorrowLineView
  batch: Batch
}

interface CheckoutGroup {
  request_id: string
  request_type: RequestType
  request_status: RequestStatus
  lines: LineEntry[]
}

const route = useRoute()
const auth = useAuthStore()
const ui = useUiStore()
const narrow = useNarrow()
const { fieldFocused, onFocusIn, onFocusOut } = useFieldFocus()

const projectId = computed(() =>
  typeof route.query.project === 'string' ? route.query.project : '',
)
const readOnly = computed(() => !auth.isManager)

const resource = useResource<ProjectDetail>(() => getProject(projectId.value), {
  immediate: false,
})

const project = computed(() => resource.data.value?.project ?? null)
const leadName = computed(() => {
  const detail = resource.data.value
  if (!detail) return '—'
  const lead = detail.members.find((member) => member.member_role === 'lead')
  return lead?.display_name ?? '—'
})

const entries = computed<LineEntry[]>(() => {
  const detail = resource.data.value
  if (!detail) return []
  const out: LineEntry[] = []
  for (const batch of detail.batches) {
    for (const line of batch.lines) out.push({ line, batch })
  }
  return out
})

const checkoutEntries = computed(() =>
  entries.value.filter((entry) => entry.line.line_status === 'ready_for_checkout'),
)
const returnEntries = computed(() =>
  entries.value.filter((entry) => entry.line.line_status === 'checked_out'),
)
const checkoutGroups = computed<CheckoutGroup[]>(() => {
  const groups = new Map<string, CheckoutGroup>()
  for (const entry of checkoutEntries.value) {
    const id = entry.batch.request.request_id
    const existing = groups.get(id)
    if (existing) {
      existing.lines.push(entry)
      continue
    }
    groups.set(id, {
      request_id: id,
      request_type: entry.batch.request.request_type,
      request_status: entry.batch.request.request_status,
      lines: [entry],
    })
  }
  return [...groups.values()]
})

/* ---------------- 四态 ---------------- */

const ready = computed(() =>
  ui.mode === 'loading' ? resource.skeleton.value : !resource.pending.value,
)

const pageVariant = computed<StateVariant | null>(() => {
  if (!projectId.value) return null
  if (ui.mode === 'empty') return 'empty'
  const failure = resource.error.value
  if (failure) {
    return failure.code === 'DEMO_FORBIDDEN' || failure.code === 'FORBIDDEN' ? 'forbidden' : 'error'
  }
  if (!resource.data.value) {
    return resource.skeleton.value || ui.mode === 'loading' ? 'loading' : null
  }
  return null
})

const stateCopy = computed(() => {
  if (ui.mode === 'empty') {
    return {
      title: '本项目没有交接记录',
      reason: '这个项目当前既没有待出库明细，也没有待签收的归还。',
      next: '换一个有明细的项目，或回项目工作台查看申请进度。',
    }
  }
  const failure = resource.error.value
  if (failure?.code === 'DEMO_FORBIDDEN' || failure?.code === 'FORBIDDEN') {
    return {
      title: '当前身份不能进入交接台',
      reason:
        failure.code === 'FORBIDDEN'
          ? failure.message
          : '当前账号没有进入交接台的权限。',
      next: '切换到设备库管理员账号（李库管 / 赵库管）后重试。',
    }
  }
  if (failure) {
    return {
      title: '交接数据没有加载出来',
      reason: failure.code === 'DEMO_ERROR' ? '这次没有取到交接数据。' : failure.message,
      next: '重试一次；若仍失败，请稍后重试或联系设备库管理员。',
    }
  }
  return {
    title: '正在加载交接数据',
    reason: '正在读取项目、批次与明细。',
    next: '',
  }
})

function reload(): void {
  void resource.retry()
}

/* 还库区已并入 P4 归还与验收台，本屏只做出库。 */

/* ---------------- 勾选 / 核对 / 备注 ---------------- */

const checkoutPicked = ref<string[]>([])
const notes = reactive<Record<string, string>>({})
/** Difference accepted by the lead: the line is still checked out and the note is recorded. */
const accepted = reactive<Record<string, boolean>>({})
const noteOpen = ref<string | null>(null)

watch(
  projectId,
  (id, previous) => {
    checkoutPicked.value = []
    noteOpen.value = null
    if (previous !== undefined) {
      attemptedSubmit.value = false
      validationError.value = null
      formError.value = ''
      notice.value = ''
    }
    for (const key of Object.keys(accepted)) delete accepted[key]
    if (id) void resource.load()
  },
  { immediate: true },
)

function isPicked(id: string): boolean {
  return checkoutPicked.value.includes(id)
}

function togglePick(id: string): void {
  const index = checkoutPicked.value.indexOf(id)
  if (index >= 0) checkoutPicked.value.splice(index, 1)
  else checkoutPicked.value.push(id)
}

function noteFor(id: string): string {
  return notes[id] ?? ''
}

function setNote(id: string, value: string): void {
  notes[id] = value
}

function hasNote(id: string): boolean {
  return (notes[id] ?? '').trim().length > 0
}

function isAccepted(id: string): boolean {
  return accepted[id] === true
}

function setAccepted(id: string, value: boolean): void {
  accepted[id] = value
}

async function toggleNote(id: string): Promise<void> {
  noteOpen.value = noteOpen.value === id ? null : id
  if (!noteOpen.value) return
  // On narrow screens the sticky action bar can cover the note editor; bring the
  // whole editor (textarea + accept switch) above it as soon as it opens.
  await nextTick()
  const field =
    document.getElementById('p9-note-' + id) ?? document.getElementById('p9-card-note-' + id)
  field?.scrollIntoView({ block: 'center' })
}

function closeNote(id: string): void {
  if (noteOpen.value === id) noteOpen.value = null
}

/* ---------------- 出库门禁 ---------------- */

function blockerFor(entry: LineEntry): string {
  const current = project.value
  if (!current) return ''
  if (current.project_status !== 'active') {
    return `项目当前为「${PROJECT_STATUS_LABELS[current.project_status]}」，不能出库`
  }
  const status = entry.batch.request.request_status
  if (status !== 'approved' && status !== 'in_progress') {
    return `申请当前为「${REQUEST_STATUS_LABELS[status]}」，不能出库`
  }
  if (entry.line.line_status !== 'ready_for_checkout') {
    return `该明细当前为「${LINE_STATUS_LABELS[entry.line.line_status]}」`
  }
  if (entry.line.disruption) {
    return `原预约受阻（${entry.line.disruption.reason}），需维修复核放行或由负责人取消换机`
  }
  const today = ui.today
  if (today < entry.line.planned_start) {
    return `预约开始日为 ${entry.line.planned_start}，未到取机日期，禁止提前出库`
  }
  if (today > entry.line.planned_end) {
    return `已超过预约结束日 ${entry.line.planned_end}，逾期不可出库，请取消后重新申请`
  }
  if (entry.line.asset.physical_status !== 'available') {
    return `${entry.line.asset.asset_code} 当前为「${
      PHYSICAL_STATUS_LABELS[entry.line.asset.physical_status]
    }」，请先处理异常`
  }
  const reservation = entry.line.reservation
  if (!reservation) {
    return `${entry.line.asset.asset_code} 缺少有效预约，不能出库`
  }
  if (reservation.reservation_status !== 'valid') {
    return `${entry.line.asset.asset_code} 的预约已${RESERVATION_STATUS_LABELS[reservation.reservation_status]}，不能出库`
  }
  return ''
}

const pickedCheckoutEntries = computed(() =>
  checkoutEntries.value.filter(
    (entry) => checkoutPicked.value.includes(entry.line.line_id) && !blockerFor(entry),
  ),
)
/** Notes without the lead's acceptance keep the line at 「待出库」 (05 Flow 3). */
const pickedBlockedByNote = computed(() =>
  pickedCheckoutEntries.value.filter(
    (entry) => hasNote(entry.line.line_id) && !isAccepted(entry.line.line_id),
  ),
)
/** Lines that may go out: no note, or a note the lead accepted. */
const pickedCandidates = computed(() =>
  pickedCheckoutEntries.value.filter(
    (entry) => !hasNote(entry.line.line_id) || isAccepted(entry.line.line_id),
  ),
)
const checkoutReady = computed(() => pickedCandidates.value)
const readyNoteCount = computed(
  () => checkoutReady.value.filter((entry) => hasNote(entry.line.line_id)).length,
)

/* 出库证据：总体照片或位置描述（二选一，05 A.11） */
const proofMode = ref<'photo' | 'location'>('photo')
const photos = ref<Evidence[]>([])
const locationText = ref('')

function setProofMode(mode: 'photo' | 'location'): void {
  proofMode.value = mode
}

const proofReady = computed(() =>
  proofMode.value === 'photo' ? photos.value.length > 0 : locationText.value.trim().length > 0,
)

const checkoutGaps = computed<string[]>(() => {
  const gaps: string[] = []
  if (!checkoutPicked.value.length) gaps.push('勾选本次实际领取的明细')
  if (pickedBlockedByNote.value.length) {
    gaps.push(
      `${pickedBlockedByNote.value.length} 件有差异备注且未确认负责人接受，本次保持「待出库」`,
    )
  }
  if (!proofReady.value) gaps.push('总体照片或位置描述')
  return gaps
})

function groupPickableIds(group: CheckoutGroup): string[] {
  return group.lines.filter((entry) => !blockerFor(entry)).map((entry) => entry.line.line_id)
}

function isGroupAllPicked(group: CheckoutGroup): boolean {
  const ids = groupPickableIds(group)
  return ids.length > 0 && ids.every((id) => checkoutPicked.value.includes(id))
}

function togglePickGroup(group: CheckoutGroup): void {
  const ids = groupPickableIds(group)
  if (ids.length === 0) return
  if (isGroupAllPicked(group)) {
    checkoutPicked.value = checkoutPicked.value.filter((id) => !ids.includes(id))
    return
  }
  for (const id of ids) {
    if (!checkoutPicked.value.includes(id)) checkoutPicked.value.push(id)
  }
}

/* ---------------- 写操作 ---------------- */

const busy = ref(false)
const attemptedSubmit = ref(false)
const validationError = ref<'lines' | 'proof' | null>(null)
const formError = ref('')
const notice = ref('')

watch([() => checkoutReady.value.length > 0, proofReady], ([hasLines, hasProof]) => {
  if (validationError.value === 'lines' && hasLines) {
    formError.value = ''
    validationError.value = null
  } else if (validationError.value === 'proof' && hasProof) {
    formError.value = ''
    validationError.value = null
  }
  if (hasLines && hasProof) {
    attemptedSubmit.value = false
  }
})

function describeApiError(error: ApiError): string {
  switch (error.code) {
    case 'CONFLICT_VERSION':
      return `${error.message}${error.currentVersion ? `（当前最新 v${error.currentVersion}）` : ''}，已自动刷新最新状态`
    case 'PROJECT_STATE_INVALID':
    case 'BATCH_STATE_INVALID':
    case 'LINE_STATE_INVALID':
    case 'GATE_AVAILABILITY':
    case 'GATE_EVIDENCE_REQUIRED':
    case 'OUT_OF_BOOKING_WINDOW':
    case 'RESERVATION_DISRUPTED':
    case 'REASON_REQUIRED':
    case 'GATE_CONFIRMATION_PENDING':
    case 'SPEC_INVALID':
    case 'GATE_CONFLICT':
      return error.message
    case 'FORBIDDEN':
      return `${error.message}：交接与应急换机仅限非本项目负责人的库管员执行。`
    case 'DEMO_ERROR':
      return '本次提交没有成功，请稍后重试。'
    case 'DEMO_FORBIDDEN':
      return '当前身份不能提交交接操作，请切换到设备库管理员账号后重试。'
    default:
      return `${error.message}；请重试一次，若仍失败请联系设备库管理员。`
  }
}

/* ---------------- 现场应急换机（CR-18 UC-12） ---------------- */

const isProjectLead = computed(() =>
  Boolean(project.value && auth.currentUser && project.value.equipment_lead_id === auth.currentUser.user_id),
)

const swapOpen = ref(false)
const swapTarget = ref<LineEntry | null>(null)
const swapCandidates = ref<AssetView[]>([])
const swapLoadingAssets = ref(false)
const swapSpareId = ref('')
const swapFaultReason = ref('')
const swapLeadConfirmed = ref(false)
const swapProofMode = ref<'photo' | 'location'>('location')
const swapLocationText = ref('')
const swapPhotos = ref<Evidence[]>([])
const swapBusy = ref(false)
const swapError = ref('')

const swapProofReady = computed(() =>
  swapProofMode.value === 'photo'
    ? swapPhotos.value.length > 0
    : swapLocationText.value.trim().length > 0,
)

const swapConfirmDisabled = computed(
  () =>
    !swapTarget.value ||
    !swapSpareId.value ||
    !swapFaultReason.value.trim() ||
    !swapLeadConfirmed.value ||
    !swapProofReady.value,
)

function swapDisabledReason(entry: LineEntry): string {
  if (isProjectLead.value) return '你是本项目设备负责人，不能自行办理本项目应急换机，请由另一位库管操作'
  if (ui.today > entry.line.planned_end) return `借用周期已于 ${entry.line.planned_end} 结束，请发起追加申请`
  return ''
}

async function openSwapDialog(entry: LineEntry): Promise<void> {
  if (readOnly.value || swapDisabledReason(entry)) return
  swapTarget.value = entry
  swapSpareId.value = ''
  swapFaultReason.value = ''
  swapLeadConfirmed.value = false
  swapProofMode.value = 'location'
  swapLocationText.value = ''
  swapPhotos.value = []
  swapError.value = ''
  swapCandidates.value = []
  swapOpen.value = true
  swapLoadingAssets.value = true
  try {
    const assets = await listAssets()
    const matches = assets.filter(
      (item) =>
        item.type_id === entry.line.asset.type_id &&
        item.instance_id !== entry.line.instance_id &&
        item.physical_status === 'available',
    )
    swapCandidates.value = matches
    swapSpareId.value = matches[0]?.instance_id ?? ''
  } catch (caught) {
    swapError.value = describeApiError(toApiError(caught))
  } finally {
    swapLoadingAssets.value = false
  }
}

async function submitEmergencySwap(): Promise<void> {
  if (swapBusy.value || !swapTarget.value || swapConfirmDisabled.value) return
  swapError.value = ''
  swapBusy.value = true
  try {
    const target = swapTarget.value
    const spare = swapCandidates.value.find((item) => item.instance_id === swapSpareId.value)
    const evidenceIds =
      swapProofMode.value === 'photo' ? swapPhotos.value.map((item) => item.evidence_id) : []
    await emergencySwap({
      faulty_line_id: target.line.line_id,
      spare_instance_id: swapSpareId.value,
      fault_reason: swapFaultReason.value.trim(),
      lead_confirmed: swapLeadConfirmed.value,
      checkout_proof: {
        evidence_id: evidenceIds[0] ?? null,
        evidence_ids: evidenceIds,
        location_description:
          swapProofMode.value === 'location' ? swapLocationText.value.trim() || null : null,
      },
    })
    swapOpen.value = false
    notice.value = `已完成现场应急换机：${target.line.asset.asset_code} 已交回「待验收」，备用机 ${
      spare?.asset_code ?? swapSpareId.value
    } 已直接出库并承继档期（${ui.today} → ${target.line.planned_end}）。`
    await resource.load()
  } catch (caught) {
    const error = toApiError(caught)
    swapError.value = describeApiError(error)
    if (isConflictError(error)) await resource.load()
  } finally {
    swapBusy.value = false
  }
}

async function submitCheckout(): Promise<void> {
  if (busy.value || readOnly.value) return
  attemptedSubmit.value = true
  validationError.value = null
  formError.value = ''
  notice.value = ''
  const readyLines = checkoutReady.value
  if (!readyLines.length) {
    validationError.value = 'lines'
    formError.value = '请先勾选并核对至少一件可出库设备。'
    return
  }
  if (!proofReady.value) {
    validationError.value = 'proof'
    formError.value =
      proofMode.value === 'photo'
        ? '请先上传至少一张总体交接照片，或切换为位置描述。'
        : '请先填写出库位置或交接说明，或切换为拍照留证。'
    return
  }
  busy.value = true
  try {
    const codes = readyLines.map((entry) => entry.line.asset.asset_code)
    const lineNotes: Record<string, string> = {}
    for (const entry of readyLines) {
      const note = notes[entry.line.line_id]?.trim()
      if (note) lineNotes[entry.line.line_id] = note
    }
    const noted = Object.keys(lineNotes).length
    const evidenceIds =
      proofMode.value === 'photo' ? photos.value.map((item) => item.evidence_id) : []
    await checkout(
      readyLines.map((entry) => entry.line.line_id),
      {
        evidence_id: evidenceIds[0] ?? null,
        location_description:
          proofMode.value === 'location' ? locationText.value.trim() || null : null,
        evidence_ids: evidenceIds,
        line_notes: lineNotes,
      },
    )
    notice.value = `已确认交接出库 ${readyLines.length} 件：${codes.join('、')}${
      noted > 0 ? `；其中 ${noted} 件差异备注已写入交接记录` : ''
    }。未勾选与未接受差异的明细保持「待出库」。`
    for (const entry of readyLines) {
      const index = checkoutPicked.value.indexOf(entry.line.line_id)
      if (index >= 0) checkoutPicked.value.splice(index, 1)
      delete notes[entry.line.line_id]
      delete accepted[entry.line.line_id]
    }
    photos.value = []
    locationText.value = ''
    noteOpen.value = null
    attemptedSubmit.value = false
    await resource.load()
  } catch (caught) {
    const error = toApiError(caught)
    formError.value = describeApiError(error)
    if (isConflictError(error)) await resource.load()
  } finally {
    busy.value = false
  }
}

</script>

<template>
  <div
    class="p9"
    :class="{ 'p9--typing': fieldFocused }"
    :data-ready="ready ? 'true' : 'false'"
    data-screen="P9"
    @focusin="onFocusIn"
    @focusout="onFocusOut"
  >
    <TaskProjectSwitcher
      kind="handover"
      :current-id="projectId"
      :current-label="project ? `${project.project_code} ${project.name}` : ''"
      :refresh-key="project"
    />
    <div v-if="!projectId" class="p9__state">
      <StatePanel
        variant="empty"
        title="未指定项目"
        reason="进入交接台前需要先选定一个项目。"
        next="从项目工作台的「交接与验收」进入，或先选择项目。"
        :show-retry="false"
      />
      <RouterLink class="gf-btn" to="/projects">返回项目工作台</RouterLink>
    </div>

    <div v-else-if="pageVariant" class="p9__state">
      <StatePanel
        :variant="pageVariant"
        :title="stateCopy.title"
        :reason="stateCopy.reason"
        :next="stateCopy.next"
        @retry="reload"
      />
    </div>

    <template v-else-if="project">
      <header class="p9__head">
        <OperationHeader
          :title="project.name"
          :code="project.project_code"
          scope="出库交接"
          :description="project.description"
        >
          <template #badges>
            <StatusBadge
              :tone="PROJECT_STATUS_TONE[project.project_status]"
              :label="`项目：${PROJECT_STATUS_LABELS[project.project_status]}`"
              dot
            />
            <StatusBadge tone="success" :label="`待出库 ${checkoutEntries.length}`" />
            <StatusBadge tone="info" :label="`已出库 ${returnEntries.length}`" />
          </template>
          <template #meta>
            <span>负责人 <strong>{{ leadName }}</strong></span>
            <span class="gf-mono">{{ formatDateRangeCompact(project.planned_start, project.planned_end) }}</span>
          </template>
          <template #actions>
            <RouterLink class="gf-btn gf-btn--sm" :to="`/projects?id=${project.project_id}`">
              返回项目工作台
            </RouterLink>
          </template>
        </OperationHeader>

        <p v-if="readOnly" class="p9__readonly" role="note">
          <AppIcon name="lock" :size="14" />
          你以设备负责人身份查看：出库与签收由库管在库房执行，本页只读。
        </p>
      </header>

      <p v-if="notice" class="p9__notice" role="status">
        <AppIcon name="check" :size="14" />
        {{ notice }}
      </p>
      <p v-if="formError" class="p9__error" role="alert">
        <AppIcon name="alert" :size="14" />
        {{ formError }}
      </p>

      <div class="p9__panels">
        <section
          id="p9-panel-checkout"
          class="p9__panel"
        >
          <StatePanel
            v-if="!checkoutEntries.length"
            variant="empty"
            compact
            title="本项目没有待出库明细"
            reason="当前没有「待出库」状态的明细：可能已全部出库、仍在审批，或已终结。"
            next="到「归还验收」签收归还，或回项目工作台确认下一批次。"
            :show-retry="false"
          />

          <template v-else>
            <p v-if="project.project_status !== 'active'" class="p9__block" role="note">
              <AppIcon name="alert" :size="14" />
              项目当前为「{{ PROJECT_STATUS_LABELS[project.project_status] }}」，不能出库。
            </p>

            <section v-for="group in checkoutGroups" :key="group.request_id" class="p9__group">
              <header class="p9__group-head">
                <h2 class="gf-section-title">
                  批次 <span class="gf-mono">{{ group.request_id }}</span>
                  <span class="p9__group-meta">
                    {{ REQUEST_TYPE_LABELS[group.request_type] }}申请 ·
                    {{ group.lines.length }} 件
                  </span>
                </h2>
                <div class="p9__group-actions">
                  <StatusBadge
                    :tone="REQUEST_STATUS_TONE[group.request_status]"
                    :label="REQUEST_STATUS_LABELS[group.request_status]"
                    size="sm"
                  />
                  <button
                    v-if="!readOnly && groupPickableIds(group).length > 0"
                    type="button"
                    class="gf-btn gf-btn--sm"
                    @click="togglePickGroup(group)"
                  >
                    {{ isGroupAllPicked(group) ? '取消全选本批' : '全选本批' }}
                  </button>
                </div>
              </header>

              <div
                v-if="!narrow"
                class="p9__table-region"
                role="region"
                :aria-label="`待出库明细表，共 ${group.lines.length} 件`"
                tabindex="0"
              >
                <table class="gf-table p9__table">
                  <colgroup>
                    <col style="width: 56px" />
                    <col style="width: 128px" />
                    <col style="width: 140px" />
                    <col />
                    <col style="width: 180px" />
                    <col style="width: 200px" />
                    <col style="width: 112px" />
                  </colgroup>
                  <thead>
                    <tr>
                      <th scope="col" class="p9__col-pick">{{ readOnly ? '#' : '勾选' }}</th>
                      <th scope="col">资产编号</th>
                      <th scope="col">出厂 SN</th>
                      <th scope="col">型号</th>
                      <th scope="col">储位</th>
                      <th scope="col">计划档期</th>
                      <th v-if="!readOnly" scope="col">差异备注</th>
                    </tr>
                  </thead>
                  <tbody>
                    <template v-for="(entry, index) in group.lines" :key="entry.line.line_id">
                      <tr :class="{ 'is-picked': isPicked(entry.line.line_id) }">
                        <td class="p9__col-pick">
                          <input
                            v-if="!readOnly"
                            type="checkbox"
                            class="p9__check"
                            :checked="isPicked(entry.line.line_id)"
                            :disabled="Boolean(blockerFor(entry))"
                            :aria-label="`勾选 ${entry.line.asset.asset_code}`"
                            @change="togglePick(entry.line.line_id)"
                          />
                          <span v-else class="gf-num p9__index">{{ index + 1 }}</span>
                        </td>
                        <td><span class="gf-code-chip">{{ entry.line.asset.asset_code }}</span></td>
                        <td class="gf-mono">{{ entry.line.asset.serial_number }}</td>
                        <td>
                          <span class="p9__cell-main">
                            {{ entry.line.asset.type_name }}
                            <AccessoryTip
                              v-if="entry.line.accessories.length"
                              :items="entry.line.accessories"
                              caption="随设备一起交付，归还时按这份清单验收"
                              foot="出库后冻结为应还基准，台账再改也不影响本单"
                            />
                          </span>
                        </td>
                        <td>{{ entry.line.asset.storage_location }}</td>
                        <td class="gf-mono">
                          {{ formatDateRangeCompact(entry.line.planned_start, entry.line.planned_end) }}
                        </td>
                        <td v-if="!readOnly">
                          <button
                            type="button"
                            class="gf-btn gf-btn--sm"
                            :aria-expanded="noteOpen === entry.line.line_id"
                            @click="toggleNote(entry.line.line_id)"
                          >
                            {{
                              hasNote(entry.line.line_id)
                                ? isAccepted(entry.line.line_id)
                                  ? '差异已接受'
                                  : '已记录'
                                : '备注'
                            }}
                          </button>
                        </td>
                      </tr>
                      <tr v-if="blockerFor(entry)" class="p9__row-note">
                        <td :colspan="readOnly ? 6 : 7">
                          <AppIcon name="alert" :size="14" />
                          {{ blockerFor(entry) }}
                        </td>
                      </tr>
                      <tr v-if="!readOnly && noteOpen === entry.line.line_id" class="p9__row-note">
                        <td colspan="7">
                          <DifferenceNote
                            :model-value="noteFor(entry.line.line_id)"
                            :field-id="`p9-note-${entry.line.line_id}`"
                            :label="`差异说明 · ${entry.line.asset.asset_code}`"
                            :accepted="isAccepted(entry.line.line_id)"
                            @update:model-value="setNote(entry.line.line_id, $event)"
                            @update:accepted="setAccepted(entry.line.line_id, $event)"
                            @close="closeNote(entry.line.line_id)"
                          />
                        </td>
                      </tr>
                    </template>
                  </tbody>
                </table>
              </div>

              <ul v-else class="p9__cards">
                <li
                  v-for="entry in group.lines"
                  :key="entry.line.line_id"
                  class="p9__card"
                  :class="{ 'is-picked': isPicked(entry.line.line_id) }"
                >
                  <div class="p9__card-head">
                    <label v-if="!readOnly" class="p9__pick">
                      <input
                        type="checkbox"
                        class="p9__check"
                        :checked="isPicked(entry.line.line_id)"
                        :disabled="Boolean(blockerFor(entry))"
                        @change="togglePick(entry.line.line_id)"
                      />
                      <span class="gf-visually-hidden">勾选 {{ entry.line.asset.asset_code }}</span>
                    </label>
                    <span class="p9__card-code gf-mono">{{ entry.line.asset.asset_code }}</span>
                    <StatusBadge
                      :tone="LINE_STATUS_TONE[entry.line.line_status]"
                      :label="LINE_STATUS_LABELS[entry.line.line_status]"
                      size="sm"
                    />
                  </div>
                  <dl class="p9__card-meta">
                    <div>
                      <dt>型号</dt>
                      <dd>{{ entry.line.asset.type_name }}</dd>
                    </div>
                    <div>
                      <dt>出厂 SN</dt>
                      <dd class="gf-mono">{{ entry.line.asset.serial_number }}</dd>
                    </div>
                    <div v-if="entry.line.accessories.length">
                      <dt>配件</dt>
                      <dd>
                        <AccessoryTip
                          :items="entry.line.accessories"
                          caption="随设备一起交付，归还时按这份清单验收"
                          foot="出库后冻结为应还基准，台账再改也不影响本单"
                        />
                      </dd>
                    </div>
                    <div>
                      <dt>储位</dt>
                      <dd>{{ entry.line.asset.storage_location }}</dd>
                    </div>
                    <div>
                      <dt>档期</dt>
                      <dd class="gf-mono p9__card-date">
                        {{ formatDateRangeCompact(entry.line.planned_start, entry.line.planned_end) }}
                      </dd>
                    </div>
                  </dl>
                  <p v-if="blockerFor(entry)" class="p9__card-block">
                    <AppIcon name="alert" :size="14" />
                    {{ blockerFor(entry) }}
                  </p>
                  <div v-if="!readOnly" class="p9__card-actions">
                    <button
                      type="button"
                      class="gf-btn gf-btn--sm"
                      :aria-expanded="noteOpen === entry.line.line_id"
                      @click="toggleNote(entry.line.line_id)"
                    >
                      {{
                        hasNote(entry.line.line_id)
                          ? isAccepted(entry.line.line_id)
                            ? '差异已接受'
                            : '已记录差异'
                          : '差异备注'
                      }}
                    </button>
                  </div>
                  <div v-if="!readOnly && noteOpen === entry.line.line_id" class="p9__card-note">
                    <DifferenceNote
                      :model-value="noteFor(entry.line.line_id)"
                      :field-id="`p9-card-note-${entry.line.line_id}`"
                      :label="`差异说明 · ${entry.line.asset.asset_code}`"
                      :accepted="isAccepted(entry.line.line_id)"
                      @update:model-value="setNote(entry.line.line_id, $event)"
                      @update:accepted="setAccepted(entry.line.line_id, $event)"
                      @close="closeNote(entry.line.line_id)"
                    />
                  </div>
                </li>
              </ul>
            </section>

            <section v-if="!readOnly" class="p9__proof" aria-labelledby="p9-proof-title">
              <h2 id="p9-proof-title" class="gf-section-title">出库证据（二选一）</h2>
              <fieldset class="p9__radios">
                <legend class="gf-visually-hidden">出库证据类型</legend>
                <label class="p9__radio">
                  <input
                    type="radio"
                    name="p9-proof"
                    value="photo"
                    :checked="proofMode === 'photo'"
                    @change="setProofMode('photo')"
                  />
                  总体照片
                </label>
                <label class="p9__radio">
                  <input
                    type="radio"
                    name="p9-proof"
                    value="location"
                    :checked="proofMode === 'location'"
                    @change="setProofMode('location')"
                  />
                  位置描述
                </label>
              </fieldset>

              <EvidenceUploader
                v-if="proofMode === 'photo'"
                v-model="photos"
                purpose="handover_general"
                label="出库总体照片"
                hint="现场拍一张整体存放照片即可，不必逐台拍摄。"
                :max="5"
              />
              <div v-else class="gf-field">
                <label class="gf-label" for="p9-location">库房位置描述</label>
                <textarea
                  id="p9-location"
                  v-model="locationText"
                  class="gf-textarea"
                  rows="2"
                  placeholder="例如：A 柜-第 2 层-03 号格，现场清点后交付负责人"
                />
              </div>

            </section>
          </template>
        </section>

        <details
          v-if="returnEntries.length"
          id="p9-panel-swap"
          class="p9__panel p9__swap-section p9__swap-details"
        >
          <summary class="p9__swap-summary">
            <h2 class="gf-section-title">
              已出库设备 · 现场应急换机
              <span class="p9__group-meta">共 {{ returnEntries.length }} 件在借</span>
            </h2>
            <AppIcon name="chevron-down" :size="16" class="p9__swap-chevron" />
          </summary>

          <p class="p9__hint">
            现场发现已出库设备故障时，可由非本项目负责人库管员办理同型号备用机应急替换。
          </p>

          <div
            v-if="!narrow"
            class="p9__table-region"
            role="region"
            aria-label="已出库设备列表"
            tabindex="0"
          >
            <table class="gf-table p9__table">
              <thead>
                <tr>
                  <th scope="col">资产编号</th>
                  <th scope="col">出厂 SN</th>
                  <th scope="col">型号</th>
                  <th scope="col">计划档期</th>
                  <th scope="col">归还状态</th>
                  <th v-if="!readOnly" scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="entry in returnEntries" :key="entry.line.line_id">
                  <td><span class="gf-code-chip">{{ entry.line.asset.asset_code }}</span></td>
                  <td class="gf-mono">{{ entry.line.asset.serial_number }}</td>
                  <td>{{ entry.line.asset.type_name }}</td>
                  <td class="gf-mono">
                    {{ formatDateRangeCompact(entry.line.planned_start, entry.line.planned_end) }}
                  </td>
                  <td>
                    <StatusBadge
                      v-if="entry.line.return_declaration"
                      tone="info"
                      label="已申请归还"
                      size="sm"
                    />
                    <span v-else class="gf-muted">使用中</span>
                  </td>
                  <td v-if="!readOnly">
                    <button
                      type="button"
                      class="gf-btn gf-btn--sm"
                      :disabled="Boolean(swapDisabledReason(entry))"
                      :title="swapDisabledReason(entry) || undefined"
                      @click="openSwapDialog(entry)"
                    >
                      应急换机
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <ul v-else class="p9__cards">
            <li v-for="entry in returnEntries" :key="entry.line.line_id" class="p9__card">
              <div class="p9__card-head">
                <span class="p9__card-code gf-mono">{{ entry.line.asset.asset_code }}</span>
                <StatusBadge
                  v-if="entry.line.return_declaration"
                  tone="info"
                  label="已申请归还"
                  size="sm"
                />
                <span v-else class="gf-muted">使用中</span>
              </div>
              <dl class="p9__card-meta">
                <div>
                  <dt>型号</dt>
                  <dd>{{ entry.line.asset.type_name }}</dd>
                </div>
                <div>
                  <dt>出厂 SN</dt>
                  <dd class="gf-mono">{{ entry.line.asset.serial_number }}</dd>
                </div>
                <div>
                  <dt>档期</dt>
                  <dd class="gf-mono p9__card-date">
                    {{ formatDateRangeCompact(entry.line.planned_start, entry.line.planned_end) }}
                  </dd>
                </div>
              </dl>
              <div v-if="!readOnly" class="p9__card-actions">
                <button
                  type="button"
                  class="gf-btn gf-btn--sm"
                  :disabled="Boolean(swapDisabledReason(entry))"
                  :title="swapDisabledReason(entry) || undefined"
                  @click="openSwapDialog(entry)"
                >
                  应急换机
                </button>
              </div>
            </li>
          </ul>
        </details>

      </div>

      <ActionDialog
        v-model="swapOpen"
        title="现场应急换机"
        :description="
          swapTarget
            ? `${swapTarget.line.asset.asset_code}（${swapTarget.line.asset.type_name}）将交回待验收并保留原预约占用至验收完成；同型号备用机将直接出库并承继剩余档期 ${ui.today} → ${swapTarget.line.planned_end}。`
            : ''
        "
        confirm-label="确认应急换机"
        :busy="swapBusy"
        :confirm-disabled="swapConfirmDisabled || swapLoadingAssets"
        @confirm="submitEmergencySwap"
      >
        <div class="p9__swap-form">
          <p v-if="swapError" class="p9__error" role="alert">
            <AppIcon name="alert" :size="14" />
            {{ swapError }}
          </p>

          <div class="gf-field">
            <label class="gf-label" for="p9-swap-spare">同型号（SPU）可用备用机</label>
            <p v-if="swapLoadingAssets" class="gf-hint">正在检索同型号可用库存…</p>
            <p v-else-if="!swapCandidates.length" class="p9__block" role="note">
              <AppIcon name="alert" :size="14" />
              当前没有同型号（SPU）的「可借用」备用机，请先协调库内调拨或走追加申请。
            </p>
            <select
              v-else
              id="p9-swap-spare"
              v-model="swapSpareId"
              class="gf-select"
            >
              <option value="" disabled>请选择备用机</option>
              <option
                v-for="asset in swapCandidates"
                :key="asset.instance_id"
                :value="asset.instance_id"
              >
                {{ asset.asset_code }} · SN {{ asset.serial_number }} · {{ asset.storage_location }}
              </option>
            </select>
          </div>

          <div class="gf-field">
            <label class="gf-label" for="p9-swap-reason">现场故障原因</label>
            <textarea
              id="p9-swap-reason"
              v-model="swapFaultReason"
              class="gf-textarea"
              rows="2"
              placeholder="例如：开机报传感器读写错误，无法录制，现场更换同型号备用机"
            />
          </div>

          <label class="p9__swap-check">
            <input v-model="swapLeadConfirmed" type="checkbox" />
            <span>已取得项目设备负责人（{{ leadName }}）现场确认同意换机</span>
          </label>

          <div class="gf-field">
            <span class="gf-label">备用机出库证据（二选一）</span>
            <fieldset class="p9__radios">
              <legend class="gf-visually-hidden">备用机出库证据类型</legend>
              <label class="p9__radio">
                <input
                  type="radio"
                  name="p9-swap-proof"
                  value="location"
                  :checked="swapProofMode === 'location'"
                  @change="swapProofMode = 'location'"
                />
                位置 / 交接说明
              </label>
              <label class="p9__radio">
                <input
                  type="radio"
                  name="p9-swap-proof"
                  value="photo"
                  :checked="swapProofMode === 'photo'"
                  @change="swapProofMode = 'photo'"
                />
                现场照片
              </label>
            </fieldset>

            <EvidenceUploader
              v-if="swapProofMode === 'photo'"
              v-model="swapPhotos"
              purpose="handover_general"
              label="备用机出库照片"
              hint="拍摄现场交接或备用机状态照片。"
              :max="3"
            />
            <template v-else>
              <label class="gf-visually-hidden" for="p9-swap-location">备用机出库位置或交接说明</label>
              <textarea
                id="p9-swap-location"
                v-model="swapLocationText"
                class="gf-textarea"
                rows="2"
                placeholder="例如：库房应急通道现场核对 SN 后交付负责人，故障机收入待检区 02 格"
              />
            </template>
          </div>
        </div>
      </ActionDialog>

      <div v-if="!readOnly" class="p9__actions" :class="{ 'is-static': fieldFocused }">
        <div class="p9__actions-info">
          <p class="p9__actions-line">
            已勾选 <strong class="gf-num">{{ checkoutPicked.length }}</strong> 件 · 可出库
            <strong class="gf-num">{{ checkoutReady.length }}</strong> 件<template
              v-if="readyNoteCount > 0"
            >
              （含差异备注 <strong class="gf-num">{{ readyNoteCount }}</strong> 件）</template
            >
          </p>
          <p
            v-if="checkoutGaps.length"
            class="p9__actions-gaps"
            :class="{ 'is-error': attemptedSubmit || Boolean(formError) }"
          >
            还需：{{ checkoutGaps.join('；') }}
          </p>
        </div>
        <button
          type="button"
          class="gf-btn gf-btn--primary p9__submit"
          data-testid="p9-checkout-submit"
          :disabled="busy"
          :aria-disabled="checkoutReady.length === 0 || !proofReady ? 'true' : undefined"
          @click="submitCheckout"
        >
          {{ busy ? '提交中…' : '确认交接出库' }}
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.p9 {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  width: 100%;
  max-width: var(--gf-content-max);
  height: 100%;
  margin: 0 auto;
  padding: var(--gf-space-xl) var(--gf-page-gutter) 0;
  overflow: hidden;
}

.p9__state {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--gf-space-md);
}

.p9__head {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  flex: none;
}

.p9__readonly {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.p9__notice,
.p9__error {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  flex: none;
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  font-size: var(--gf-text-micro);
  line-height: 1.45;
}

.p9__notice {
  border: var(--gf-border-width) solid var(--gf-color-success);
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success-ink);
}

.p9__error {
  border: var(--gf-border-width) solid var(--gf-color-danger);
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.p9__panels {
  flex: 1 1 auto;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
  padding-bottom: var(--gf-space-lg);
}

.p9__panel {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  padding-top: var(--gf-space-lg);
  outline-offset: 2px;
}

.p9__block {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-danger);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
  font-size: var(--gf-text-micro);
}

.p9__hint {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.p9__group {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.p9__group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
}

.p9__group-meta {
  margin-left: var(--gf-space-xs);
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-regular);
  color: var(--gf-color-ink-secondary);
}

.p9__table-region {
  overflow-x: auto;
  overscroll-behavior: contain;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.p9__table-region:focus-visible {
  outline: var(--gf-focus-width) solid var(--gf-color-focus);
  outline-offset: 2px;
}

.p9__table {
  min-width: 640px;
}

.p9__table caption {
  padding: var(--gf-space-md) var(--gf-space-md) 0;
  text-align: left;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.p9__col-pick {
  width: 56px;
  text-align: center;
}

.p9__check {
  width: 18px;
  height: 18px;
  margin: 0;
  accent-color: var(--gf-color-primary);
  vertical-align: middle;
}

.p9__index {
  color: var(--gf-color-ink-muted);
}

.p9__cell-main {
  display: block;
}

.p9__verify {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  cursor: pointer;
}

.p9__row-note td {
  padding: var(--gf-space-sm) var(--gf-space-md);
  background-color: var(--gf-color-surface-soft);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

/* Read-only handover trail: what was handed over, by whom, with which photos. */
.p9__handover-row td {
  padding: var(--gf-space-sm) var(--gf-space-md) var(--gf-space-md);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  background-color: var(--gf-color-surface-soft);
}

.p9__handover {
  display: flex;
  align-items: baseline;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
  margin: 0;
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.p9__handover-tag {
  padding: 1px 6px;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-neutral-bg);
  color: var(--gf-color-neutral-ink);
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
}

.p9__handover-note {
  color: var(--gf-color-warning-ink);
  font-weight: var(--gf-weight-medium);
}

.p9__thumbs {
  display: flex;
  gap: var(--gf-space-xs);
  flex-wrap: wrap;
  margin-top: var(--gf-space-xs);
}

.p9__thumb {
  width: 56px;
  height: 42px;
  object-fit: cover;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface);
}

.p9__card-handover {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  padding-top: var(--gf-space-sm);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.p9__row-note :deep(svg) {
  display: inline-block;
  margin-right: var(--gf-space-xs);
  vertical-align: -2px;
}

.p9__table tr.is-picked {
  background-color: var(--gf-color-primary-subtle);
}

.p9__cards {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.p9__card {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.p9__card.is-picked {
  border-color: var(--gf-color-primary);
  background-color: var(--gf-color-primary-subtle);
}

.p9__card-head {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
}

.p9__pick {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--gf-control-height-touch);
  height: var(--gf-control-height-touch);
  margin: calc(-1 * var(--gf-space-sm));
}

.p9__card-code {
  font-family: var(--gf-font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--gf-text-code);
  color: var(--gf-color-ink);
}

.p9__card-meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--gf-space-xs) var(--gf-space-md);
  margin: 0;
}

.p9__card-meta div {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.p9__card-meta dt {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-muted);
}

.p9__card-meta dd {
  margin: 0;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
  overflow-wrap: anywhere;
}

.p9__card-date {
  white-space: nowrap;
}

.p9__card-block {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-xs);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-danger);
}

.p9__card-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
}

.p9__card-note {
  padding-top: var(--gf-space-sm);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.p9__proof {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.p9__radios {
  display: flex;
  gap: var(--gf-space-lg);
  margin: 0;
  padding: 0;
  border: 0;
}

.p9__radio {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  font-size: var(--gf-text-body);
  color: var(--gf-color-ink);
  cursor: pointer;
}

.p9__radio input {
  width: 16px;
  height: 16px;
  margin: 0;
  accent-color: var(--gf-color-primary);
}

.p9__early {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.p9__early-list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.p9__early-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.p9__early-main {
  min-width: 0;
}

.p9__early-code {
  font-family: var(--gf-font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--gf-text-code);
  color: var(--gf-color-ink);
}

.p9__actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex: none;
  padding: var(--gf-space-md) 0;
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  background-color: var(--gf-color-canvas);
}

.p9__actions-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.p9__actions-line {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.p9__actions-gaps {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.p9__actions-gaps.is-error {
  color: var(--gf-color-danger);
}

.p9__submit {
  flex: none;
}

.p9__submit[aria-disabled='true'] {
  background-color: var(--gf-color-surface-soft);
  border-color: var(--gf-color-hairline-strong);
  color: var(--gf-color-ink-secondary);
}

.p9__submit[aria-disabled='true']:hover:not(:disabled) {
  background-color: var(--gf-color-neutral-bg);
  border-color: var(--gf-color-hairline-strong);
}

@media (max-width: 1023px) {
  .p9 {
    height: auto;
    overflow: visible;
    padding-bottom: var(--gf-space-2xl);
  }

  .p9__panels {
    overflow: visible;
  }
}

@media (max-width: 767px) {
  .p9 {
    gap: var(--gf-space-sm);
    padding-top: var(--gf-space-md);
  }

  .p9__panel {
    gap: var(--gf-space-md);
    padding-top: var(--gf-space-md);
  }

  .p9__cards {
    gap: var(--gf-space-sm);
  }

  .p9__card {
    gap: 6px;
    padding: var(--gf-space-sm) var(--gf-space-md);
  }

  /* Keep the last row (including an open difference note) scrollable above the
     sticky action bar instead of hiding its controls underneath. */
  .p9__panels {
    padding-bottom: calc(var(--gf-control-height-touch) + var(--gf-space-2xl));
  }

  .p9__actions {
    position: sticky;
    bottom: 0;
    z-index: 5;
    flex-direction: column;
    align-items: stretch;
    gap: 6px;
    padding: var(--gf-space-xs) 0 calc(var(--gf-space-xs) + env(safe-area-inset-bottom));
  }

  .p9__actions.is-static {
    position: static;
  }

  .p9__submit {
    width: 100%;
    min-height: var(--gf-control-height-touch);
  }

  .p9__card-meta {
    gap: var(--gf-space-sm) var(--gf-space-sm);
  }

  /* Checkbox and radio rows are label-wrapped, so the label is the finger
     target; it grows to 44px and the box itself to 20px for a visible hit. */
  .p9__verify,
  .p9__radio {
    min-height: var(--gf-control-height-touch);
  }

  .p9__verify input,
  .p9__radio input,
  .p9__check {
    width: 20px;
    height: 20px;
  }
}

.p9__evidence {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
}

.p9__evidence-link {
  color: var(--gf-color-info);
  font-family: var(--gf-font-mono);
  font-size: var(--gf-text-code);
  text-decoration: underline;
  text-underline-offset: 0.18em;
}

.p9__group-actions {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
}

.p9__receipt {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: var(--gf-space-md) var(--gf-space-lg);
  margin-bottom: var(--gf-space-md);
  padding: var(--gf-space-md) var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

/* The explainer spans both columns; the two proof fields sit side by side. */
.p9__receipt > .gf-hint {
  grid-column: 1 / -1;
}

@media (max-width: 1023px) {
  .p9__receipt {
    grid-template-columns: minmax(0, 1fr);
  }
}

.p9__swap-section {
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  padding-top: var(--gf-space-lg);
}

.p9__swap-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  min-height: var(--gf-control-height);
  cursor: pointer;
  list-style: none;
}

.p9__swap-summary::-webkit-details-marker {
  display: none;
}

.p9__swap-chevron {
  flex: none;
  color: var(--gf-color-ink-secondary);
  transition: transform var(--gf-duration-fast) var(--gf-ease-out);
}

.p9__swap-details[open] .p9__swap-chevron {
  transform: rotate(180deg);
}

.p9__swap-form {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.p9__swap-check {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
  cursor: pointer;
}
</style>
