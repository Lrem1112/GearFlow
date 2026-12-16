<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import AccessoryTip from '@/components/AccessoryTip.vue'
import AppIcon from '@/components/AppIcon.vue'
import Drawer from '@/components/Drawer.vue'
import ActionDialog from '@/components/review/ActionDialog.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import EvidenceUploader from '@/components/operations/EvidenceUploader.vue'
import EvidencePreviewDialog from '@/components/operations/EvidencePreviewDialog.vue'
import OperationHeader from '@/components/operations/OperationHeader.vue'
import TaskProjectSwitcher from '@/components/operations/TaskProjectSwitcher.vue'
import PhotoCarousel from '@/components/operations/PhotoCarousel.vue'
import { assetSrc } from '@/components/operations/evidence'
import type { PreviewImage } from '@/components/operations/evidence'
import { isCommandEnter } from '@/components/operations/imeEnter'
import { useFieldFocus } from '@/components/operations/useFieldFocus'
import {
  archiveProject,
  closeLoss,
  getAsset,
  getProject,
  inspect,
  inspectMany,
  receive,
  recordReturnEvidence,
  toApiError,
} from '@/api'
import type { ApiError } from '@/api'
import { useResource } from '@/composables/useResource'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import { isConflictError } from '@/utils/errorCopy'
import { formatDateTime } from '@/utils/format'
import type {
  AccessoryItem,
  AssetDetail,
  Batch,
  BorrowLineView,
  DamageRecord,
  DamageSeverity,
  Evidence,
  EvidencePurpose,
  GateItem,
  InspectionRecord,
  ProjectDetail,
  ResponsibilityKind,
} from '@/types/entities'
import type { StateVariant } from '@/types/ui'
import {
  CATEGORY_LABELS,
  DAMAGE_SEVERITY_LABELS,
  DAMAGE_SEVERITY_TONE,
  INSPECTION_RESULT_LABELS,
  INSPECTION_RESULT_TONE,
  LINE_STATUS_LABELS,
  LINE_STATUS_TONE,
  PHYSICAL_STATUS_LABELS,
  PHYSICAL_STATUS_TONE,
  PROJECT_STATUS_LABELS,
  PROJECT_STATUS_TONE,
  REQUEST_STATUS_LABELS,
  REQUEST_TYPE_LABELS,
} from '@/types/labels'

/* P4 · 归还双轨验收工作台（05 A.6）
 * 顶部收口区（归档门禁 + 遗失记录）不随表单滚动；左待验清单 320px + 右成色比对与双轨表单。
 * 完好轨：总体照片或位置描述二选一；异常轨：等级 + 描述 + 责任结论 + 至少一张特写。
 * 写操作只经 @/api，成功后重新读取项目详情。 */

interface LineEntry {
  line: BorrowLineView
  batch: Batch
}

type InspectionView = InspectionRecord & { inspector_name: string; damage: DamageRecord | null }

const SEVERITIES: DamageSeverity[] = ['minor', 'moderate', 'severe']
const RESPONSIBILITY_LABELS: Record<ResponsibilityKind, string> = {
  user: '具体责任人',
  no_fault: '无过失 / 自然损耗',
}
const TERMINAL_LINE_STATUS = ['inspected', 'cancelled', 'closed_lost', 'rejected']

const route = useRoute()
const auth = useAuthStore()
const ui = useUiStore()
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
const memberOptions = computed(() => resource.data.value?.members ?? [])

const entries = computed<LineEntry[]>(() => {
  const detail = resource.data.value
  if (!detail) return []
  const out: LineEntry[] = []
  for (const batch of detail.batches) {
    for (const line of batch.lines) out.push({ line, batch })
  }
  return out
})

const pendingLines = computed(() =>
  entries.value.filter((entry) => entry.line.line_status === 'awaiting_inspection'),
)
const inspectedLines = computed(() =>
  entries.value.filter((entry) => entry.line.line_status === 'inspected'),
)
const lostLines = computed(() =>
  entries.value.filter((entry) => entry.line.line_status === 'closed_lost'),
)

/** Returned lines only: devices still out belong to P9, not the inspection list. */
/** Devices still out: the warehouse confirms receipt here instead of a separate return page. */
const returnEntries = computed(() =>
  entries.value.filter((entry) => entry.line.line_status === 'checked_out'),
)

interface ReceiveGroup {
  key: string
  return_id: string | null
  location: string | null
  evidence: Array<{ evidence_id: string; object_reference: string }>
  lines: LineEntry[]
}

const receiveGroups = computed<ReceiveGroup[]>(() => {
  const groups = new Map<string, ReceiveGroup>()
  for (const entry of returnEntries.value) {
    const declaration = entry.line.return_declaration
    const key = declaration?.return_id ?? 'undeclared'
    const existing = groups.get(key)
    if (existing) {
      existing.lines.push(entry)
      continue
    }
    groups.set(key, {
      key,
      return_id: declaration?.return_id ?? null,
      location: declaration?.location_description ?? null,
      evidence: declaration?.evidence ?? [],
      lines: [entry],
    })
  }
  return [...groups.values()]
})

const checklistEntries = computed(() =>
  entries.value.filter((entry) =>
    ['awaiting_inspection', 'inspected', 'closed_lost'].includes(entry.line.line_status),
  ),
)

const evidencePreviewOpen = ref(false)
const evidencePreviewImages = ref<PreviewImage[]>([])
const evidencePreviewIndex = ref(0)

function openEvidencePreview(
  items: Array<{ evidence_id: string; object_reference: string }>,
  index: number,
): void {
  evidencePreviewImages.value = items.map((item) => ({
    id: item.evidence_id,
    src: assetSrc(item.object_reference, item.evidence_id),
    caption: `留证 ${item.evidence_id}`,
  }))
  evidencePreviewIndex.value = index
  evidencePreviewOpen.value = true
}

/* ---------------- 四态 ---------------- */

const detailReady = computed(() => {
  if (!selectedEntry.value) return true
  if (assetResource.pending.value) return false
  return assetDetail.value !== null || assetResource.error.value !== null
})

const ready = computed(() => {
  const base = ui.mode === 'loading' ? resource.skeleton.value : !resource.pending.value
  return base && detailReady.value
})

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
      title: '本项目没有待验收设备',
      reason: '设备签收归还后才会出现在待验收清单里，当前没有待验明细。',
      next: '换一个有待验收明细的项目，或回项目工作台查看归还进度。',
    }
  }
  const failure = resource.error.value
  if (failure?.code === 'DEMO_FORBIDDEN' || failure?.code === 'FORBIDDEN') {
    return {
      title: '当前身份不能进入归还验收',
      reason:
        failure.code === 'FORBIDDEN'
          ? failure.message
          : '当前账号没有进入归还验收的权限。',
      next: '切换到设备库管理员账号（李库管 / 赵库管）后重试。',
    }
  }
  if (failure) {
    return {
      title: '验收数据没有加载出来',
      reason: failure.code === 'DEMO_ERROR' ? '这次没有取到验收数据。' : failure.message,
      next: '重试一次；若仍失败，请稍后重试或联系设备库管理员。',
    }
  }
  return { title: '正在加载验收数据', reason: '正在读取项目、批次与待验明细。', next: '' }
})

function reload(): void {
  void resource.retry()
}

/* ---------------- 选择与资产详情 ---------------- */

const selectedKey = ref('')
const insStep = ref<'receive' | 'inspect'>('inspect')
const stepPickedManually = ref(false)

function selectStep(step: 'receive' | 'inspect'): void {
  stepPickedManually.value = true
  insStep.value = step
  formError.value = ''
}

const selectedEntry = computed(
  () => entries.value.find((entry) => entry.line.line_id === selectedKey.value) ?? null,
)
const isPending = computed(() => selectedEntry.value?.line.line_status === 'awaiting_inspection')

/** The batch-level return receipt (overall photo or location) recorded at P9 receipt. */
const returnReceipt = computed(() => {
  const line =
    selectedEntry.value?.line ??
    entries.value.find((entry) =>
      entry.line.handovers.some((handover) => handover.kind === 'receive'),
    )?.line
  return line?.handovers.find((handover) => handover.kind === 'receive') ?? null
})

watch(entries, (list) => {
  if (!stepPickedManually.value) {
    insStep.value =
      checklistEntries.value.length === 0 && returnEntries.value.length > 0 ? 'receive' : 'inspect'
  }
  if (!list.length) {
    selectedKey.value = ''
    return
  }
  if (selectedKey.value && list.some((entry) => entry.line.line_id === selectedKey.value)) return
  const next =
    list.find((entry) => entry.line.line_status === 'awaiting_inspection') ??
    list.find((entry) => entry.line.line_status === 'inspected') ??
    null
  selectedKey.value = next?.line.line_id ?? ''
})

function selectLine(id: string): void {
  selectedKey.value = id
  formError.value = ''
  resetForm()
}

const assetCode = computed(() => selectedEntry.value?.line.asset.asset_code ?? '')
const assetResource = useResource<AssetDetail>(() => getAsset(assetCode.value), { immediate: false })

watch(
  assetCode,
  (code) => {
    if (code) void assetResource.load()
  },
  { immediate: true },
)

/** Only trust the asset payload once it matches the selected line's asset code. */
const assetDetail = computed(() => {
  const detail = assetResource.data.value
  if (!detail) return null
  return detail.asset.asset_code === assetCode.value ? detail : null
})

const baselineImages = computed(() => {
  const detail = assetDetail.value
  if (!detail) return []
  return detail.evidence
    .filter((item) => item.purpose === 'baseline')
    .map((item) => ({
      id: item.evidence_id,
      src: assetSrc(item.object_reference, item.evidence_id),
      caption: `入库基准特写 · ${detail.asset.asset_code} · ${formatDateTime(item.uploaded_at)}`,
    }))
})

const baselineEmptyText = computed(() =>
  assetResource.pending.value
    ? '正在读取入库基准特写…'
    : '该设备没有入库基准特写，按现场外观与入库备注判断。',
)

const currentInspection = computed<InspectionView | null>(() => {
  const entry = selectedEntry.value
  const detail = assetDetail.value
  if (!entry || !detail) return null
  return (
    detail.inspections.find((item) => item.line_id === entry.line.line_id && item.is_current) ?? null
  )
})

const closeupImages = computed(() => {
  const detail = assetDetail.value
  const inspection = currentInspection.value
  if (!detail || !inspection || !inspection.damage) return []
  return detail.evidence
    .filter(
      (item) =>
        item.purpose === 'damage_closeup' &&
        item.target_type === 'damage' &&
        item.target_id === inspection.damage?.damage_id,
    )
    .map((item) => ({
      id: item.evidence_id,
      src: assetSrc(item.object_reference, item.evidence_id),
      caption: `损坏特写 · ${detail.asset.asset_code} · ${formatDateTime(item.uploaded_at)}`,
    }))
})

/** Overall photos bound to the current inspection record (intact branch). */
const inspectionEvidenceImages = computed(() => {
  const detail = assetDetail.value
  const inspection = currentInspection.value
  if (!detail || !inspection) return []
  return detail.evidence
    .filter(
      (item) => item.target_type === 'inspection' && item.target_id === inspection.inspection_id,
    )
    .map((item) => ({
      id: item.evidence_id,
      src: assetSrc(item.object_reference, item.evidence_id),
      caption: `验收总体留证 · ${detail.asset.asset_code} · ${formatDateTime(item.uploaded_at)}`,
    }))
})

function responsibilityText(damage: DamageRecord): string {
  if (damage.responsibility_kind === 'no_fault') return RESPONSIBILITY_LABELS.no_fault
  const member = memberOptions.value.find((item) => item.user_id === damage.responsible_user_id)
  return member ? `${member.display_name}（具体责任人）` : damage.responsible_user_id ?? '具体责任人'
}

/* ---------------- 双轨表单 ---------------- */

const form = reactive({
  /** 完好 is exclusive with the two abnormal outcomes; damage and missing may co-exist. */
  intact: true,
  damaged: false,
  missing: false,
  severity: '' as '' | DamageSeverity,
  description: '',
  missingNote: '',
  responsibility: 'no_fault' as ResponsibilityKind,
  responsibleUserId: '',
  evidence: [] as Evidence[],
  /** accessory_id -> 实还数量; untouched items default to the expected quantity. */
  missingCounts: {} as Record<string, number>,
})

function resetForm(): void {
  form.intact = true
  form.damaged = false
  form.missing = false
  form.severity = ''
  form.description = ''
  form.missingNote = ''
  form.responsibility = 'no_fault'
  form.responsibleUserId = ''
  form.evidence = []
  form.missingCounts = {}
}

/** 完好 excludes 损坏/配件缺失; the two abnormal outcomes can both be checked. */
function toggleOutcome(kind: 'intact' | 'damaged' | 'missing'): void {
  if (kind === 'intact') {
    form.intact = true
    form.damaged = false
    form.missing = false
  } else {
    form.intact = false
    form[kind] = !form[kind]
    if (!form.damaged && !form.missing) form.intact = true
  }
  form.evidence = []
}

const selectedAccessories = computed(() => selectedEntry.value?.line.accessories ?? [])

function accessoryActual(item: AccessoryItem): number {
  const value = form.missingCounts[item.accessory_id]
  return typeof value === 'number' ? value : item.expected_qty
}

function setAccessoryActual(item: AccessoryItem, value: number): void {
  const clamped = Math.max(0, Math.min(item.expected_qty, Math.round(value) || 0))
  form.missingCounts = { ...form.missingCounts, [item.accessory_id]: clamped }
}

function missingLabel(item: AccessoryItem): string {
  return `缺 ${item.expected_qty - accessoryActual(item)}`
}

const missingItems = computed(() =>
  selectedAccessories.value
    .map((item) => ({
      accessory_id: item.accessory_id,
      name: item.name,
      unit: item.unit,
      expected_qty: item.expected_qty,
      actual_qty: accessoryActual(item),
    }))
    .filter((item) => item.actual_qty < item.expected_qty),
)

function setSeverity(level: DamageSeverity): void {
  form.severity = level
}

function setResponsibility(kind: ResponsibilityKind): void {
  form.responsibility = kind
  if (kind === 'no_fault') form.responsibleUserId = ''
}

// Declared after the form state: the immediate callback resets it, so it must not
// run before `form` is initialised.
watch(
  projectId,
  (id) => {
    selectedKey.value = ''
    stepPickedManually.value = false
    resetForm()
    if (id) void resource.load()
  },
  { immediate: true },
)

// Intact returns use the dedicated inspection purpose; handover photos keep
// 'handover_general' so existing handover rows stay valid.
const evidencePurpose = computed<EvidencePurpose>(() =>
  form.damaged ? 'damage_closeup' : 'inspection_general',
)

const gaps = computed<string[]>(() => {
  if (!isPending.value) return []
  const out: string[] = []
  if (form.intact) return out
  if (form.damaged) {
    if (!form.severity) out.push('损坏等级（轻微 / 中等 / 严重）')
    if (!form.description.trim()) out.push('损坏部位与具体故障描述')
    if (!form.evidence.some((item) => item.purpose === 'damage_closeup')) {
      out.push('至少一张局部特写（单次最多 5 张）')
    }
  }
  if (form.missing && missingItems.value.length === 0) {
    out.push('实际缺少的配件与数量')
  }
  if (form.responsibility === 'user' && !form.responsibleUserId) {
    out.push('具体责任人（或标记为无过失 / 自然损耗）')
  }
  return out
})

const submitBusy = ref(false)
const formError = ref('')
const notice = ref('')

function describeApiError(error: ApiError): string {
  switch (error.code) {
    case 'CONFLICT_VERSION':
      return `${error.message}${error.currentVersion ? `（当前最新 v${error.currentVersion}）` : ''}，已自动刷新最新状态`
    case 'LINE_STATE_INVALID':
    case 'BATCH_STATE_INVALID':
      return `${error.message}，已自动刷新最新状态`
    case 'GATE_DAMAGE_INCOMPLETE':
    case 'GATE_RESPONSIBILITY_REQUIRED':
    case 'GATE_EVIDENCE_REQUIRED':
    case 'PROJECT_STATE_INVALID':
    case 'GATE_PENDING_REQUEST':
    case 'GATE_OPEN_LINES':
      return error.message
    case 'FORBIDDEN':
      return `${error.message}：验收与归档只能由设备库管理员执行。`
    case 'DEMO_ERROR':
      return '这次操作没有成功，请稍后重试。'
    case 'DEMO_FORBIDDEN':
      return '当前身份不能提交验收，请切换到设备库管理员账号后重试。'
    default:
      return `${error.message}；请重试一次，若仍失败请联系设备库管理员。`
  }
}

async function submitInspection(): Promise<void> {
  const entry = selectedEntry.value
  if (!entry || submitBusy.value || readOnly.value) return
  if (gaps.value.length) {
    formError.value = `还缺：${gaps.value.join('；')}`
    return
  }
  submitBusy.value = true
  formError.value = ''
  notice.value = ''
  try {
    const code = entry.line.asset.asset_code
    const abnormal = form.damaged || form.missing
    await inspect(entry.line.line_id, {
      result: abnormal ? 'abnormal' : 'intact',
      damage: form.damaged
        ? {
            severity: form.severity as DamageSeverity,
            description: form.description.trim(),
            responsibility_kind: form.responsibility,
            responsible_user_id:
              form.responsibility === 'user' ? form.responsibleUserId || null : null,
          }
        : null,
      missing_items: form.missing ? missingItems.value : [],
      evidence_ids: form.evidence.map((item) => item.evidence_id),
      location_description: null,
    })
    if (!abnormal) {
      notice.value = `${code} 已按「完好入库」验收：设备转「可使用」，占用已释放。`
    } else if (form.damaged) {
      notice.value = `${code} 已按「损坏」验收：设备转「待维修」，事故留证已归档。`
    } else {
      notice.value = `${code} 已按「配件缺失」验收：设备仍可使用，缺件已记录。`
    }
    const previous = entry.line.line_id
    resetForm()
    await resource.load()
    const next = entries.value.find(
      (item) => item.line.line_status === 'awaiting_inspection' && item.line.line_id !== previous,
    )
    selectedKey.value = next?.line.line_id ?? previous
    // The detail pane keeps its own asset payload: refresh it so the new record,
    // its photos and the updated device status show without a manual reload.
    if (selectedKey.value === previous) await assetResource.load()
  } catch (caught) {
    const error = toApiError(caught)
    formError.value = describeApiError(error)
    if (isConflictError(error)) {
      await resource.load()
      if (assetCode.value) await assetResource.load()
    }
  } finally {
    submitBusy.value = false
  }
}

function onDescriptionKeydown(event: KeyboardEvent): void {
  if (!isCommandEnter(event)) return
  event.preventDefault()
  void submitInspection()
}

const receiptOpen = ref(false)
const receiptEvidence = ref<Evidence[]>([])
const receiptNote = ref('')
const receiptBusy = ref(false)

async function saveReceipt(): Promise<void> {
  const lineIds = entries.value
    .filter((entry) => entry.line.handovers.some((handover) => handover.kind === 'receive'))
    .map((entry) => entry.line.line_id)
  if (!lineIds.length) return
  receiptBusy.value = true
  formError.value = ''
  try {
    await recordReturnEvidence(lineIds, {
      evidence_ids: receiptEvidence.value.map((item) => item.evidence_id),
      location_description: receiptNote.value.trim() || null,
    })
    receiptOpen.value = false
    receiptEvidence.value = []
    receiptNote.value = ''
    await resource.load()
  } catch (caught) {
    const error = toApiError(caught)
    formError.value = describeApiError(error)
    if (isConflictError(error)) await resource.load()
  } finally {
    receiptBusy.value = false
  }
}

const batchPassOpen = ref(false)
const batchPassAcked = ref(false)
const batchPassBusy = ref(false)

/** Whole list in one action: the batch receipt is the evidence, so no per-device upload. */
async function confirmBatchPass(): Promise<void> {
  if (batchPassBusy.value || readOnly.value) return
  const targets = pendingLines.value
  if (!targets.length) {
    batchPassOpen.value = false
    return
  }
  batchPassBusy.value = true
  formError.value = ''
  notice.value = ''
  try {
    const result = await inspectMany(
      targets.map((entry) => entry.line.line_id),
      {
        result: 'intact',
        damage: null,
        missing_items: [],
        evidence_ids: [],
        location_description: null,
      },
    )
    batchPassOpen.value = false
    notice.value = result.failed.length
      ? `已通过 ${result.done} 件；${result.failed.length} 件未通过：${result.failed[0].message}`
      : `${result.done} 件设备已按「完好入库」验收。`
    await resource.load()
  } catch (caught) {
    const error = toApiError(caught)
    formError.value = describeApiError(error)
    batchPassOpen.value = false
    if (isConflictError(error)) await resource.load()
  } finally {
    batchPassBusy.value = false
  }
}

/** One click for the common case: intact, no per-item photo, batch receipt already recorded. */
async function passLine(entry: LineEntry): Promise<void> {
  if (submitBusy.value || readOnly.value) return
  if (entry.line.line_status !== 'awaiting_inspection') return
  submitBusy.value = true
  formError.value = ''
  notice.value = ''
  try {
    await inspect(entry.line.line_id, {
      result: 'intact',
      damage: null,
      missing_items: [],
      evidence_ids: [],
      location_description: null,
    })
    notice.value = entry.line.asset.asset_code + ' 已按「完好入库」验收。'
    await resource.load()
  } catch (caught) {
    const error = toApiError(caught)
    formError.value = describeApiError(error)
    if (isConflictError(error)) await resource.load()
  } finally {
    submitBusy.value = false
  }
}

function openDamaged(entry: LineEntry): void {
  selectLine(entry.line.line_id)
  resetForm()
  form.intact = false
  form.damaged = true
}

/* ---------------- 归档门禁 ---------------- */

/** Lines that still block archiving: not terminal and not part of a rejected batch. */
const openLines = computed(() =>
  entries.value.filter((entry) => {
    if (entry.batch.request.request_status === 'rejected') return false
    return !TERMINAL_LINE_STATUS.includes(entry.line.line_status)
  }),
)

/** Compact status histogram so the gate detail stays one line on a narrow card. */
const openLineSummary = computed(() => {
  const counts = new Map<string, number>()
  for (const entry of openLines.value) {
    const label = LINE_STATUS_LABELS[entry.line.line_status]
    counts.set(label, (counts.get(label) ?? 0) + 1)
  }
  return [...counts.entries()].map(([label, count]) => `${label} ${count}`).join(' · ')
})

const isArchived = computed(() => project.value?.project_status === 'archived')

const archiveGate = computed<GateItem[]>(() => {
  const detail = resource.data.value
  if (!detail) return []
  const current = detail.project
  const archived = current.project_status === 'archived'
  const completed = current.project_status === 'completed'

  // Archived is a terminal read-only state, not a missing action: show a green
  // success gate instead of the red "归档未执行 / 归档未通过" failure.
  if (archived) {
    return [
      {
        key: 'status',
        label: '项目已归档',
        ok: true,
        detail: '归档成功：项目进入只读终态，清单、交接与验收记录保留',
      },
      {
        key: 'lines',
        label: '明细全部终结',
        ok: true,
        detail: '归档时已校验无未终结明细；记录不可再修改',
      },
      {
        key: 'requests',
        label: '无待处理申请',
        ok: true,
        detail: '归档后不可新增或重开申请',
      },
      {
        key: 'archive',
        label: '只读终态',
        ok: true,
        detail: '不可重复归档；归档记录保持只读',
      },
    ]
  }

  const pendingRequests = detail.batches.filter(
    (batch) => batch.request.request_status === 'pending_approval',
  )
  return [
    {
      key: 'status',
      label: '项目已完成',
      ok: completed,
      detail: completed
        ? '项目状态为「已完成」，可执行归档'
        : `项目当前为「${PROJECT_STATUS_LABELS[current.project_status]}」，需负责人先在项目工作台标记拍摄完毕`,
    },
    {
      key: 'lines',
      label: '无未终结明细',
      ok: openLines.value.length === 0,
      detail:
        openLines.value.length === 0
          ? '全部明细已终结（已验收 / 已关闭 / 已取消 / 已驳回）'
          : `还有 ${openLines.value.length} 件未完成：${openLineSummary.value}`,
    },
    {
      key: 'requests',
      label: '无待处理申请',
      ok: pendingRequests.length === 0,
      detail:
        pendingRequests.length === 0
          ? '没有待审批或待负责人确认的申请'
          : `还有待审批或待确认的申请：${pendingRequests
              .map((batch) => batch.request.request_id)
              .join('、')}`,
    },
    {
      key: 'archive',
      label: '归档未执行',
      ok: true,
      detail: '归档后不可再新增申请或出库',
    },
  ]
})

const failingCount = computed(() => archiveGate.value.filter((item) => !item.ok).length)
const gateOpen = computed(
  () => archiveGate.value.length > 0 && archiveGate.value.every((item) => item.ok),
)
const canArchive = computed(() => gateOpen.value && !readOnly.value && !isArchived.value)

/** Why the archive button is disabled; surfaced as the visible read-only hint. */
const archiveHint = computed(() => {
  if (isArchived.value) return '项目已归档：归档为只读终态，不能重复执行。'
  if (readOnly.value) return '只有设备库管理员可以归档项目。'
  if (!gateOpen.value) return `还有 ${failingCount.value} 项归档门禁未满足。`
  return '归档后不可再新增申请或出库。'
})

const gateDrawerOpen = ref(false)
const archiveOpen = ref(false)
const archiveBusy = ref(false)
const archiveError = ref('')

function openArchive(): void {
  if (!canArchive.value) return
  archiveError.value = ''
  archiveOpen.value = true
}

async function confirmArchive(): Promise<void> {
  if (!canArchive.value || archiveBusy.value) return
  archiveBusy.value = true
  archiveError.value = ''
  try {
    await archiveProject(projectId.value)
    archiveOpen.value = false
    notice.value = `项目 ${project.value?.project_code ?? ''} 已归档：清单与验收记录转为只读，不可再新增申请。`
    await resource.load()
  } catch (caught) {
    archiveError.value = describeApiError(toApiError(caught))
  } finally {
    archiveBusy.value = false
  }
}


/* ---------------- 待收到（原 P9 还库区） ---------------- */

const receivePicked = ref<string[]>([])
const receiveLocation = ref("")
const receiveEvidence = ref<Evidence[]>([])
const receiveBusy = ref(false)
const receiveProofMode = ref<'location' | 'photo'>('location')

function toggleReceive(lineId: string): void {
  receivePicked.value = receivePicked.value.includes(lineId)
    ? receivePicked.value.filter((id) => id !== lineId)
    : [...receivePicked.value, lineId]
}

function toggleReceiveAll(): void {
  const ids = returnEntries.value.map((entry) => entry.line.line_id)
  receivePicked.value =
    ids.length > 0 && ids.every((id) => receivePicked.value.includes(id)) ? [] : ids
}

async function confirmReceive(): Promise<void> {
  if (receiveBusy.value || readOnly.value) return
  if (!receivePicked.value.length) {
    formError.value = "请先勾选实物已到的设备"
    return
  }
  receiveBusy.value = true
  formError.value = ""
  notice.value = ""
  try {
    await receive(receivePicked.value, {
      location_description: receiveLocation.value.trim() || null,
      evidence_ids: receiveEvidence.value.map((item) => item.evidence_id),
    })
    notice.value = `已确认收到 ${receivePicked.value.length} 件，转「待验收」。`
    receivePicked.value = []
    receiveLocation.value = ""
    receiveEvidence.value = []
    await resource.load()
    if (returnEntries.value.length === 0 && checklistEntries.value.length > 0) {
      insStep.value = 'inspect'
    }
  } catch (caught) {
    formError.value = describeApiError(toApiError(caught))
  } finally {
    receiveBusy.value = false
  }
}

/* 遗失登记：库管发起，负责人确认 */
const lossTarget = ref<LineEntry | null>(null)
const lossReason = ref("")
const lossBusy = ref(false)

function askLoss(entry: LineEntry): void {
  lossTarget.value = entry
  lossReason.value = ""
}

async function submitLoss(): Promise<void> {
  const entry = lossTarget.value
  if (!entry || lossBusy.value) return
  if (!lossReason.value.trim()) {
    formError.value = "请写明遗失原因"
    return
  }
  lossBusy.value = true
  formError.value = ""
  try {
    await closeLoss(projectId.value, entry.line.line_id, lossReason.value.trim())
    notice.value = `已登记 ${entry.line.asset.asset_code} 遗失，等待负责人确认。`
    lossTarget.value = null
    receivePicked.value = receivePicked.value.filter((id) => id !== entry.line.line_id)
    await resource.load()
  } catch (caught) {
    formError.value = describeApiError(toApiError(caught))
  } finally {
    lossBusy.value = false
  }
}

/* ---------------- 遗失入口（只展示既有能力） ---------------- */

interface LossRecord {
  code: string
  reason: string
  admin: string
  lead: string
  /** null while the lead has not answered yet. */
  at: string | null
  status: 'pending' | 'confirmed' | 'rejected'
}

const lossOpen = ref(false)
const lossLoading = ref(false)
const lossError = ref('')
const lossRecords = ref<LossRecord[]>([])

async function openLoss(): Promise<void> {
  lossOpen.value = true
  lossError.value = ''
  if (lossRecords.value.length || lossLoading.value) return
  const lost = lostLines.value
  if (!lost.length) return
  lossLoading.value = true
  try {
    const details = await Promise.all(lost.map((entry) => getAsset(entry.line.asset.asset_code)))
    lossRecords.value = details.flatMap((detail) => {
      const closure = detail.loss_closure
      if (!closure) return []
      return [
        {
          code: detail.asset.asset_code,
          reason: closure.reason,
          admin: closure.admin_id,
          lead: closure.lead_id,
          at: closure.confirmed_at,
          status: closure.status,
        },
      ]
    })
  } catch (caught) {
    lossError.value = describeApiError(toApiError(caught))
  } finally {
    lossLoading.value = false
  }
}
</script>

<template>
  <div
    class="ins"
    :class="{ 'ins--typing': fieldFocused }"
    :data-ready="ready ? 'true' : 'false'"
    data-screen="P4"
    @focusin="onFocusIn"
    @focusout="onFocusOut"
  >
    <TaskProjectSwitcher
      kind="inspect"
      :current-id="projectId"
      :current-label="project ? `${project.project_code} ${project.name}` : ''"
      :refresh-key="project"
    />
    <div v-if="!projectId" class="ins__state">
      <StatePanel
        variant="empty"
        title="未指定项目"
        reason="进入归还验收前需要先选定一个项目。"
        next="从项目工作台的「交接与验收」进入，或先选择项目。"
        :show-retry="false"
      />
      <RouterLink class="gf-btn" to="/projects">返回项目工作台</RouterLink>
    </div>

    <div v-else-if="pageVariant" class="ins__state">
      <StatePanel
        :variant="pageVariant"
        :title="stateCopy.title"
        :reason="stateCopy.reason"
        :next="stateCopy.next"
        @retry="reload"
      />
    </div>

    <template v-else-if="project">
      <div class="ins__top">
        <OperationHeader :title="project.name" :code="project.project_code" scope="归还验收">
          <template #badges>
            <StatusBadge
              :tone="PROJECT_STATUS_TONE[project.project_status]"
              :label="`项目：${PROJECT_STATUS_LABELS[project.project_status]}`"
              dot
            />
            <StatusBadge tone="warning" :label="`待验收 ${pendingLines.length}`" />
            <StatusBadge tone="success" :label="`已验收 ${inspectedLines.length}`" />
            <StatusBadge v-if="lostLines.length" tone="neutral" :label="`遗失关闭 ${lostLines.length}`" />
          </template>
          <template #meta>
            <span>负责人 <strong>{{ leadName }}</strong></span>
            <span class="gf-mono">{{ project.planned_start }} → {{ project.planned_end }}</span>
          </template>
          <template #actions>
            <RouterLink class="gf-btn gf-btn--sm" :to="`/projects?id=${project.project_id}`">
              返回项目工作台
            </RouterLink>
            <button
              type="button"
              class="gf-btn"
              data-testid="p4-gates"
              :aria-label="`归档门禁：${isArchived ? '已归档' : gateOpen ? '全部满足' : failingCount + ' 项未满足'}`"
              @click="gateDrawerOpen = true"
            >
              <AppIcon :name="gateOpen || isArchived ? 'check' : 'alert'" :size="14" />
              归档门禁
              <span class="ins__gate-count">
                {{ isArchived ? '已归档' : gateOpen ? '全部满足' : failingCount + ' 项未满足' }}
              </span>
            </button>
            <button
              type="button"
              class="gf-btn"
              :class="{ 'gf-btn--primary': canArchive }"
              data-testid="p4-archive"
              :disabled="!canArchive"
              :title="archiveHint"
              @click="openArchive"
            >
              {{ isArchived ? '项目已归档' : '完成验收并归档' }}
            </button>
            <button type="button" class="gf-btn" @click="openLoss">遗失记录</button>
          </template>
        </OperationHeader>

        <nav class="ins__steps" aria-label="归还验收步骤">
          <button
            type="button"
            class="ins__step"
            :class="{ 'is-active': insStep === 'receive' }"
            :aria-pressed="insStep === 'receive'"
            data-testid="p4-step-receive"
            @click="selectStep('receive')"
          >
            <span>1. 实物签收</span>
            <span class="ins__step-count gf-num">{{ returnEntries.length }}</span>
          </button>
          <button
            type="button"
            class="ins__step"
            :class="{ 'is-active': insStep === 'inspect' }"
            :aria-pressed="insStep === 'inspect'"
            data-testid="p4-step-inspect"
            @click="selectStep('inspect')"
          >
            <span>2. 逐件验收</span>
            <span class="ins__step-count gf-num">{{ pendingLines.length }}</span>
          </button>
        </nav>

        <div
          v-if="
            insStep === 'inspect' &&
            !readOnly &&
            (!returnReceipt ||
              (!returnReceipt.evidence.length && !returnReceipt.location_description))
          "
          class="ins__receipt"
        >
          <span class="ins__receipt-text">归还总体留证未补录</span>
          <button type="button" class="gf-btn gf-btn--sm" @click="receiptOpen = true">
            补录总体留证
          </button>
        </div>

      </div>

      <Drawer v-model="receiptOpen" title="补录归还留证" width="440px">
        <div class="gf-field">
          <label class="gf-label" for="ins-receipt-note">位置描述</label>
          <textarea
            id="ins-receipt-note"
            v-model="receiptNote"
            class="gf-textarea"
            rows="2"
            placeholder="例如：已回库房待验区-02"
          />
        </div>
        <div class="gf-field">
          <span class="gf-label">总体照片（与位置描述二选一）</span>
          <EvidenceUploader
            v-model="receiptEvidence"
            purpose="handover_general"
            label="归还总体照片"
            hint="一张覆盖本批设备的照片即可。"
            :max="5"
          />
        </div>
        <template #footer>
          <button type="button" class="gf-btn" @click="receiptOpen = false">取消</button>
          <button
            type="button"
            class="gf-btn gf-btn--primary"
            :disabled="receiptBusy || (!receiptEvidence.length && !receiptNote.trim())"
            @click="saveReceipt"
          >
            {{ receiptBusy ? '保存中…' : '保存留证' }}
          </button>
        </template>
      </Drawer>

      <p v-if="notice" class="ins__notice" role="status">
        <AppIcon name="check" :size="14" />
        {{ notice }}
      </p>
      <p v-if="formError" class="ins__error" role="alert">
        <AppIcon name="alert" :size="14" />
        {{ formError }}
      </p>

      <section v-if="insStep === 'receive'" class="ins__receive" aria-label="待收到">
        <StatePanel
          v-if="!returnEntries.length"
          variant="empty"
          compact
          title="没有待签收设备"
          reason="本项目当前没有已出库待签收归还的设备。"
          next="可切换到「2. 逐件验收」继续完成待验清单。"
          retry-label="前往逐件验收"
          action-icon="arrow-right"
          @retry="selectStep('inspect')"
        />
        <template v-else>
        <header class="ins__list-head">
          <h2 class="gf-section-title">
            待收到 <span class="gf-num">({{ returnEntries.length }})</span>
          </h2>
          <div class="ins__list-tools">
            <span class="gf-hint">勾选实物已到的设备，确认后进入验收</span>
            <button type="button" class="gf-btn gf-btn--sm" @click="toggleReceiveAll">
              {{ receivePicked.length === returnEntries.length ? "取消全选" : "全选" }}
            </button>
          </div>
        </header>

        <div class="ins__receive-body">
          <div class="ins__receive-list">
            <div v-for="group in receiveGroups" :key="group.key" class="ins__receive-group">
              <div class="ins__receive-head">
                <span class="ins__receive-title">
                  {{ group.return_id ? "已申报" : "未申报归还" }}
                </span>
                <span class="gf-num ins__receive-count">{{ group.lines.length }} 件</span>
                <span v-if="group.location" class="ins__receive-place">
                  归还地点：{{ group.location }}
                </span>
                <span v-if="group.evidence.length" class="ins__receive-evidence">
                  留证
                  <button
                    v-for="(item, index) in group.evidence"
                    :key="item.evidence_id"
                    type="button"
                    class="ins__receive-evidence-link"
                    :title="`点击查看留证图片 ${item.evidence_id}`"
                    @click="openEvidencePreview(group.evidence, index)"
                  >
                    {{ item.evidence_id }}
                  </button>
                </span>
              </div>
              <table class="gf-table ins__receive-table">
                <tbody>
                  <tr v-for="entry in group.lines" :key="entry.line.line_id">
                    <td class="ins__receive-pick">
                      <input
                        type="checkbox"
                        :checked="receivePicked.includes(entry.line.line_id)"
                        :aria-label="`勾选收到 ${entry.line.asset.asset_code}`"
                        @change="toggleReceive(entry.line.line_id)"
                      />
                    </td>
                    <td><span class="gf-code-chip">{{ entry.line.asset.asset_code }}</span></td>
                    <td>{{ entry.line.asset.type_name }}</td>
                    <td class="gf-mono ins__receive-dates">
                      {{ entry.line.planned_start }} → {{ entry.line.planned_end }}
                    </td>
                    <td class="ins__receive-actions">
                      <button
                        type="button"
                        class="gf-btn gf-btn--sm gf-btn--quiet"
                        @click="askLoss(entry)"
                      >
                        登记遗失
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <aside class="ins__proof" aria-label="归还留证">
            <h3 class="ins__proof-title">归还留证</h3>
            <p class="gf-hint">给未申报的设备补一条留证，地点与照片二选一。</p>
            <div class="ins__proof-tabs" role="radiogroup" aria-label="留证方式">
              <label class="ins__proof-tab" :class="{ 'is-active': receiveProofMode === 'location' }">
                <input
                  type="radio"
                  name="p4-proof"
                  value="location"
                  :checked="receiveProofMode === 'location'"
                  @change="receiveProofMode = 'location'"
                />
                位置描述
              </label>
              <label class="ins__proof-tab" :class="{ 'is-active': receiveProofMode === 'photo' }">
                <input
                  type="radio"
                  name="p4-proof"
                  value="photo"
                  :checked="receiveProofMode === 'photo'"
                  @change="receiveProofMode = 'photo'"
                />
                总体照片
              </label>
            </div>
            <input
              v-if="receiveProofMode === 'location'"
              v-model="receiveLocation"
              class="gf-input"
              type="text"
              placeholder="例如：库房待验区-02"
            />
            <EvidenceUploader
              v-else
              v-model="receiveEvidence"
              purpose="handover_general"
              label="归还总体照片"
              hint="一张覆盖这批设备的照片即可。"
              :max="5"
            />
            <p class="gf-hint">已申报的归还自带地点与照片，<br />不用在这里重复填写。</p>
          </aside>
        </div>

        <div class="ins__receive-foot">
          <span class="gf-hint">
            已勾选 <span class="gf-num">{{ receivePicked.length }}</span> 件
          </span>
          <button
            type="button"
            class="gf-btn gf-btn--primary"
            data-testid="p4-receive"
            :disabled="receiveBusy || !receivePicked.length"
            @click="confirmReceive"
          >
            {{ receiveBusy ? "处理中…" : "确认收到" }}
          </button>
        </div>
        </template>
      </section>

      <div v-else class="ins__body">
        <section class="ins__list" aria-label="待验收清单">
          <header class="ins__list-head">
            <h2 class="gf-section-title">待验收清单</h2>
            <div class="ins__list-tools">
              <p class="ins__list-count">
                已验收 <span class="gf-num">{{ inspectedLines.length }}</span> /
                <span class="gf-num">{{ checklistEntries.length }}</span> 件
              </p>
              <button
                v-if="!readOnly && pendingLines.length"
                type="button"
                class="gf-btn gf-btn--sm"
                data-testid="p4-pass-all"
                :disabled="submitBusy || batchPassBusy"
                @click="batchPassOpen = true; batchPassAcked = false"
              >
                <AppIcon name="check" :size="14" />
                一键通过
              </button>
            </div>
          </header>
          <p v-if="!entries.length" class="ins__list-empty">本项目没有待验收设备。</p>
          <div v-else class="ins__table-wrap" role="region" tabindex="0" aria-label="待验收设备表">
            <table class="gf-table ins__table">
              <colgroup>
                <col style="width: 128px" />
                <col />
                <col style="width: 88px" />
                <col style="width: 110px" />
                <col style="width: 132px" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">资产编号</th>
                  <th scope="col">名称</th>
                  <th scope="col">类别</th>
                  <th scope="col">验收状态</th>
                  <th scope="col" class="ins__actions-head">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="entry in checklistEntries"
                  :key="entry.line.line_id"
                  :class="{ 'is-active': selectedKey === entry.line.line_id }"
                  @click="selectLine(entry.line.line_id)"
                >
                  <td><span class="gf-code-chip">{{ entry.line.asset.asset_code }}</span></td>
                  <td>{{ entry.line.asset.type_name }}</td>
                  <td>{{ CATEGORY_LABELS[entry.line.asset.category_code] }}</td>
                  <td>
                    <StatusBadge
                      :tone="entry.line.line_status === 'awaiting_inspection' ? 'warning' : LINE_STATUS_TONE[entry.line.line_status]"
                      :label="entry.line.line_status === 'awaiting_inspection' ? '待验收' : LINE_STATUS_LABELS[entry.line.line_status]"
                      size="sm"
                    />
                  </td>
                  <td class="ins__row-actions">
                    <template v-if="entry.line.line_status === 'awaiting_inspection' && !readOnly">
                      <button
                        type="button"
                        class="gf-btn gf-btn--sm"
                        :disabled="submitBusy"
                        @click.stop="passLine(entry)"
                      >
                        通过
                      </button>
                      <button type="button" class="gf-btn gf-btn--sm" @click.stop="openDamaged(entry)">
                        异常
                      </button>
                    </template>
                    <span v-else class="gf-muted">—</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section class="ins__detail" aria-label="验收详情">
          <StatePanel
            v-if="!selectedEntry"
            variant="empty"
            compact
            title="从左侧选择一件设备"
            reason="左侧「待验收」里的每一条都可以打开成色比对与双轨验收表单。"
            next="若左侧为空，说明本项目没有待验收明细。"
            :show-retry="false"
          />

          <template v-else>
            <header class="ins__detail-head">
              <div class="ins__detail-title">
                <span class="ins__detail-code gf-mono">{{ selectedEntry.line.asset.asset_code }}</span>
                <h2 class="gf-section-title">{{ selectedEntry.line.asset.type_name }}</h2>
              </div>
              <div class="ins__detail-badges">
                <StatusBadge
                  :tone="LINE_STATUS_TONE[selectedEntry.line.line_status]"
                  :label="LINE_STATUS_LABELS[selectedEntry.line.line_status]"
                  size="sm"
                />
                <StatusBadge
                  :tone="PHYSICAL_STATUS_TONE[selectedEntry.line.asset.physical_status]"
                  :label="`设备：${PHYSICAL_STATUS_LABELS[selectedEntry.line.asset.physical_status]}`"
                  size="sm"
                />
              </div>
              <dl class="ins__detail-meta">
                <div>
                  <dt>出厂 SN</dt>
                  <dd class="gf-mono">{{ selectedEntry.line.asset.serial_number }}</dd>
                </div>
                <div>
                  <dt>储位</dt>
                  <dd>{{ selectedEntry.line.asset.storage_location }}</dd>
                </div>
                <div v-if="selectedEntry.line.accessories.length">
                  <dt>随附配件</dt>
                  <dd>
                    <AccessoryTip
                      :items="selectedEntry.line.accessories"
                      caption="出库时随设备交付的清单，按此验收"
                      foot="应还数量以出库快照为准，不受台账后续修改影响"
                    />
                  </dd>
                </div>
                <div>
                  <dt>计划档期</dt>
                  <dd class="gf-mono">
                    {{ selectedEntry.line.planned_start }} → {{ selectedEntry.line.planned_end }}
                  </dd>
                </div>
                <div>
                  <dt>所属批次</dt>
                  <dd>
                    <span class="gf-mono">{{ selectedEntry.batch.request.request_id }}</span>
                    · {{ REQUEST_TYPE_LABELS[selectedEntry.batch.request.request_type] }} ·
                    {{ REQUEST_STATUS_LABELS[selectedEntry.batch.request.request_status] }}
                  </dd>
                </div>
              </dl>
            </header>

            <details class="ins__compare-wrap">
              <summary class="ins__compare-summary">
                <span>档案对照</span>
                <span class="ins__compare-hint">基准特写 · 成色比对</span>
                <AppIcon name="chevron-down" :size="14" class="ins__compare-chevron" />
              </summary>
              <div class="ins__compare">
                <div class="ins__baseline">
                <h3 class="gf-label">入库基准特写</h3>
                <PhotoCarousel
                  :images="baselineImages"
                  label="入库基准特写翻页"
                  :empty-text="baselineEmptyText"
                />
              </div>
              <div class="ins__cmp-region" role="region" aria-label="成色比对表" tabindex="0">
                <table class="ins__cmp">
                  <thead>
                    <tr>
                      <th scope="col">比对项</th>
                      <th scope="col">入库基准</th>
                      <th scope="col">本次现场</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <th scope="row">外观成色</th>
                      <td>{{ selectedEntry.line.asset.condition }}</td>
                      <td>
                        <template v-if="isPending">待查验</template>
                        <template v-else-if="currentInspection">
                          <StatusBadge
                            :tone="INSPECTION_RESULT_TONE[currentInspection.result]"
                            :label="INSPECTION_RESULT_LABELS[currentInspection.result]"
                            size="sm"
                          />
                        </template>
                        <template v-else>—</template>
                      </td>
                    </tr>
                    <tr>
                      <th scope="row">入库备注</th>
                      <td>{{ selectedEntry.line.asset.note || '无' }}</td>
                      <td>
                        <template v-if="currentInspection?.damage">
                          {{ currentInspection.damage.description }}
                        </template>
                        <template v-else-if="currentInspection">未发现新增损伤</template>
                        <template v-else>待查验</template>
                      </td>
                    </tr>
                    <tr>
                      <th scope="row">入库日期</th>
                      <td class="gf-mono">{{ selectedEntry.line.asset.commissioned_at }}</td>
                      <td class="gf-mono">
                        {{ currentInspection ? formatDateTime(currentInspection.inspected_at) : '—' }}
                      </td>
                    </tr>
                    <tr>
                      <th scope="row">损坏等级</th>
                      <td>—</td>
                      <td>
                        <StatusBadge
                          v-if="currentInspection?.damage"
                          :tone="DAMAGE_SEVERITY_TONE[currentInspection.damage.severity]"
                          :label="DAMAGE_SEVERITY_LABELS[currentInspection.damage.severity]"
                          size="sm"
                        />
                        <template v-else>—</template>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              </div>
            </details>

            <form v-if="isPending && !readOnly" class="ins__form" @submit.prevent="submitInspection">
              <fieldset class="ins__tracks">
                <legend class="gf-label">查验结论（可多选）</legend>

                <div class="ins__track-card" :class="{ 'is-active': form.intact }">
                  <label class="ins__track">
                    <input type="checkbox" :checked="form.intact" @change="toggleOutcome('intact')" />
                    <span class="ins__track-body">
                      <span class="ins__track-title">完好入库</span>
                      <span class="ins__track-desc">设备转「可使用」，占用释放。</span>
                    </span>
                  </label>
                </div>

                <div class="ins__track-card" :class="{ 'is-active': form.damaged }">
                  <label class="ins__track">
                    <input type="checkbox" :checked="form.damaged" @change="toggleOutcome('damaged')" />
                    <span class="ins__track-body">
                      <span class="ins__track-title">损坏</span>
                      <span class="ins__track-desc">需等级、描述、责任人与至少一张特写。</span>
                    </span>
                  </label>
                  <div v-if="form.damaged" class="ins__track-fields">
                    <fieldset class="ins__severity">
                      <legend class="gf-label">损坏等级</legend>
                      <label v-for="level in SEVERITIES" :key="level" class="ins__pill">
                        <input type="radio" name="ins-severity" :value="level" :checked="form.severity === level" @change="setSeverity(level)" />
                        {{ DAMAGE_SEVERITY_LABELS[level] }}
                      </label>
                    </fieldset>
                    <div class="gf-field">
                      <label class="gf-label" for="ins-desc">损坏部位与具体故障描述</label>
                      <textarea id="ins-desc" v-model="form.description" class="gf-textarea" rows="3" placeholder="例如：机身顶部磕碰凹陷，HDMI 接口松动，通电后偶发死机" @keydown="onDescriptionKeydown" />
                    </div>
                    <div class="gf-field">
                      <span class="gf-label">局部特写（至少 1 张，最多 5 张）</span>
                      <EvidenceUploader v-model="form.evidence" :purpose="evidencePurpose" label="损坏局部特写" hint="至少一张局部特写才能提交异常定损。" :max="5" />
                    </div>
                  </div>
                </div>

                <div class="ins__track-card" :class="{ 'is-active': form.missing }">
                  <label class="ins__track">
                    <input type="checkbox" :checked="form.missing" @change="toggleOutcome('missing')" />
                    <span class="ins__track-body">
                      <span class="ins__track-title">配件缺失</span>
                      <span class="ins__track-desc">记缺件与数量，照片选填。</span>
                    </span>
                  </label>
                  <div v-if="form.missing" class="ins__track-fields">
                    <p v-if="!selectedAccessories.length" class="gf-hint">
                      这台设备没有登记随附配件清单，无法记录缺件。
                    </p>
                    <ul v-else class="ins__missing">
                      <li v-for="item in selectedAccessories" :key="item.accessory_id">
                        <span class="ins__missing-name">{{ item.name }}</span>
                        <span class="ins__missing-qty">
                          应还 <strong class="gf-num">{{ item.expected_qty }}</strong>
                          {{ item.unit }}
                        </span>
                        <label class="ins__missing-input">
                          实还
                          <input type="number" class="gf-input" min="0" :max="item.expected_qty" :value="accessoryActual(item)" @input="setAccessoryActual(item, Number(($event.target as HTMLInputElement).value))" />
                        </label>
                        <StatusBadge v-if="accessoryActual(item) < item.expected_qty" tone="danger" :label="missingLabel(item)" size="sm" />
                      </li>
                    </ul>
                    <textarea v-model="form.missingNote" class="gf-textarea" rows="2" placeholder="缺件说明（选填）：例如机身盖在转场时遗失" />
                    <div class="gf-field">
                      <span class="gf-label">照片（选填）</span>
                      <EvidenceUploader v-model="form.evidence" :purpose="evidencePurpose" label="缺件照片" hint="可拍空位或包装；缺件不强制照片。" :max="5" />
                    </div>
                  </div>
                </div>
              </fieldset>

              <template v-if="!form.intact">
                <fieldset class="ins__severity">
                  <legend class="gf-label">责任结论</legend>
                  <label class="ins__pill">
                    <input type="radio" name="ins-responsibility" value="user" :checked="form.responsibility === 'user'" @change="setResponsibility('user')" />
                    {{ RESPONSIBILITY_LABELS.user }}
                  </label>
                  <label class="ins__pill">
                    <input type="radio" name="ins-responsibility" value="no_fault" :checked="form.responsibility === 'no_fault'" @change="setResponsibility('no_fault')" />
                    {{ RESPONSIBILITY_LABELS.no_fault }}
                  </label>
                </fieldset>
                <div v-if="form.responsibility === 'user'" class="gf-field">
                  <label class="gf-label" for="ins-owner">具体责任人</label>
                  <select id="ins-owner" v-model="form.responsibleUserId" class="gf-select">
                    <option value="">请选择具体责任人</option>
                    <option v-for="member in memberOptions" :key="member.user_id" :value="member.user_id">
                      {{ member.display_name }}（{{ member.member_role === 'lead' ? '设备负责人' : '参与者' }}）
                    </option>
                  </select>
                </div>
              </template>
              <p v-if="gaps.length" class="ins__gaps" role="status">
                还缺：{{ gaps.join('；') }}
              </p>
            </form>

            <p v-else-if="isPending && readOnly" class="ins__accessory" role="note">
              <AppIcon name="lock" :size="14" />
              只读：验收由设备库管理员在库房提交，负责人可查看基准与成色比对。
            </p>

            <section v-else class="ins__record" aria-labelledby="ins-record-title">
              <h2 id="ins-record-title" class="gf-section-title">验收记录（只读）</h2>
              <p v-if="!currentInspection" class="gf-hint">
                {{
                  assetResource.pending
                    ? '正在读取验收记录与留证照片…'
                    : '该明细已验收，但没有可读取的验收记录。'
                }}
              </p>
              <template v-else>
                <dl class="ins__record-list">
                  <div>
                    <dt>验收结论</dt>
                    <dd>
                      <StatusBadge
                        :tone="INSPECTION_RESULT_TONE[currentInspection.result]"
                        :label="INSPECTION_RESULT_LABELS[currentInspection.result]"
                        size="sm"
                      />
                    </dd>
                  </div>
                  <div>
                    <dt>验收人</dt>
                    <dd>{{ currentInspection.inspector_name }}</dd>
                  </div>
                  <div>
                    <dt>验收时间</dt>
                    <dd class="gf-mono">{{ formatDateTime(currentInspection.inspected_at) }}</dd>
                  </div>
                  <div>
                    <dt>设备现状</dt>
                    <dd>
                      {{ PHYSICAL_STATUS_LABELS[selectedEntry.line.asset.physical_status] }}
                    </dd>
                  </div>
                  <div v-if="currentInspection.damage">
                    <dt>损坏等级</dt>
                    <dd>
                      <StatusBadge
                        :tone="DAMAGE_SEVERITY_TONE[currentInspection.damage.severity]"
                        :label="DAMAGE_SEVERITY_LABELS[currentInspection.damage.severity]"
                        size="sm"
                      />
                    </dd>
                  </div>
                  <div v-if="currentInspection.damage">
                    <dt>责任结论</dt>
                    <dd>{{ responsibilityText(currentInspection.damage) }}</dd>
                  </div>
                </dl>
                <p class="ins__record-note">{{ currentInspection.note }}</p>
                <p v-if="!readOnly" class="ins__amend-link">
                  <RouterLink
                    :to="'/admin/assets/' + selectedEntry.line.asset.asset_code"
                    class="gf-btn gf-btn--sm"
                  >
                    去设备履历补充历史资料或查看修订版本
                  </RouterLink>
                </p>
                <div v-if="closeupImages.length" class="ins__closeups">
                  <h3 class="gf-label">损坏特写留证</h3>
                  <PhotoCarousel
                    :images="closeupImages"
                    label="损坏特写翻页"
                    empty-text="该次验收没有特写照片。"
                  />
                </div>
                <div v-if="inspectionEvidenceImages.length" class="ins__closeups">
                  <h3 class="gf-label">验收总体留证</h3>
                  <PhotoCarousel
                    :images="inspectionEvidenceImages"
                    label="验收总体留证翻页"
                    empty-text="该次验收没有总体照片。"
                  />
                </div>
              </template>
            </section>
          </template>
        </section>
      </div>

      <div v-if="insStep === 'inspect' && !readOnly && isPending" class="ins__actions" :class="{ 'is-static': fieldFocused }">
        <div class="ins__actions-info">
          <p class="ins__actions-line">
            当前：{{ selectedEntry?.line.asset.asset_code }} ·
            {{ form.intact ? '完好入库' : form.damaged && form.missing ? '损坏 + 缺件' : form.damaged ? '损坏' : '配件缺失' }}
          </p>
          <p v-if="gaps.length" class="ins__actions-gaps">还缺：{{ gaps.join('；') }}</p>
        </div>
        <button
          type="button"
          class="gf-btn gf-btn--primary ins__submit"
          data-testid="p4-submit"
          :disabled="submitBusy || gaps.length > 0"
          @click="submitInspection"
        >
          {{ submitBusy ? '提交中…' : form.intact ? '提交完好验收' : '提交异常验收' }}
        </button>
      </div>
    </template>

    <ActionDialog
      v-model="batchPassOpen"
      title="全部按「完好入库」验收？"
      :description="`${pendingLines.length} 件待验收设备将一次通过，各自释放占用。`"
      confirm-label="全部通过"
      :busy="batchPassBusy"
      :confirm-disabled="!batchPassAcked"
      @update:model-value="batchPassAcked = false"
      @confirm="confirmBatchPass"
    >
      <ul class="ins__pass-list">
        <li v-for="entry in pendingLines" :key="entry.line.line_id">
          <span class="gf-code-chip">{{ entry.line.asset.asset_code }}</span>
          <span>{{ entry.line.asset.type_name }}</span>
          <span v-if="entry.line.accessories.length" class="gf-hint">
            配件 {{ entry.line.accessories.length }} 项
          </span>
        </li>
      </ul>
      <p class="gf-hint">
        留证按批次记录，不逐台拍照；有损坏或配件缺失的设备请单独提交。
      </p>
      <label class="ins__ack">
        <input v-model="batchPassAcked" type="checkbox" />
        <span>我已清点实物与随附配件，确认以上设备均完好</span>
      </label>
    </ActionDialog>

    <ActionDialog
      :model-value="lossTarget !== null"
      title="登记遗失"
      :description="lossTarget ? `${lossTarget.line.asset.asset_code} · ${lossTarget.line.asset.type_name}` : ''"
      confirm-label="提交遗失"
      tone="danger"
      :busy="lossBusy"
      @update:model-value="lossTarget = null"
      @confirm="submitLoss"
    >
      <div class="gf-field">
        <label class="gf-label" for="p4-loss-reason">遗失原因（必填）</label>
        <textarea
          id="p4-loss-reason"
          v-model="lossReason"
          class="gf-textarea"
          rows="3"
          placeholder="例如：转场途中遗失，现场与全组确认未找到"
        />
      </div>
      <p class="gf-hint">
        提交后由项目负责人确认；确认后明细转「已关闭（遗失）」，设备转「已弃用」。
      </p>
    </ActionDialog>
    <Drawer
      v-model="gateDrawerOpen"
      title="归档门禁"
      description="三项全部满足后才能完成验收并归档。"
      width="440px"
    >
      <ul class="ins__gates">
        <li
          v-for="item in archiveGate"
          :key="item.key"
          class="ins__gate"
          :class="{ 'is-ok': item.ok }"
        >
          <span class="ins__gate-icon" aria-hidden="true">
            <AppIcon :name="item.ok ? 'check' : 'alert'" :size="14" />
          </span>
          <span class="ins__gate-body">
            <span class="ins__gate-label">{{ item.label }}</span>
            <span class="ins__gate-detail">{{ item.detail }}</span>
          </span>
        </li>
      </ul>
      <template #footer>
        <button type="button" class="gf-btn" @click="gateDrawerOpen = false">关闭</button>
      </template>
    </Drawer>

    <Drawer
      v-model="archiveOpen"
      title="确认归档项目"
      description="归档后不可再新增申请"
      width="460px"
    >
      <div class="ins__confirm">
        <p>
          项目
          <strong>{{ project?.name }}</strong>
          （<span class="gf-mono">{{ project?.project_code }}</span>）将转为「已归档」：清单、交接与验收记录保留为只读，不可再新增申请或出库。
        </p>
        <ul class="ins__confirm-gates">
          <li v-for="item in archiveGate" :key="item.key" :class="{ 'is-ok': item.ok }">
            <AppIcon :name="item.ok ? 'check' : 'alert'" :size="14" />
            <span><strong>{{ item.label }}</strong> · {{ item.detail }}</span>
          </li>
        </ul>
        <p v-if="archiveError" class="ins__error" role="alert">{{ archiveError }}</p>
      </div>
      <template #footer>
        <button type="button" class="gf-btn" @click="archiveOpen = false">取消</button>
        <button
          type="button"
          class="gf-btn gf-btn--primary"
          :disabled="archiveBusy || !canArchive"
          @click="confirmArchive"
        >
          {{ archiveBusy ? '归档中…' : '确认归档' }}
        </button>
      </template>
    </Drawer>

    <Drawer v-model="lossOpen" title="遗失记录（项目收口）" description="遗失不进入成色定损表单" width="480px">
      <div class="ins__loss">
        <p v-if="lossLoading" role="status" class="gf-hint">正在读取既有遗失记录…</p>
        <p v-else-if="lossError" class="ins__error" role="alert">{{ lossError }}</p>
        <ul v-else-if="lossRecords.length" class="ins__loss-list">
          <li v-for="record in lossRecords" :key="record.code">
            <p class="ins__loss-code gf-mono">{{ record.code }}</p>
            <p>{{ record.reason }}</p>
            <p class="gf-hint">
              登记 <span class="gf-mono">{{ record.admin }}</span> ·
              <template v-if="record.at">
                负责人确认 <span class="gf-mono">{{ record.lead }}</span> ·
                <span class="gf-mono">{{ formatDateTime(record.at) }}</span>
              </template>
              <template v-else>
                等待 <span class="gf-mono">{{ record.lead }}</span> 确认
              </template>
            </p>
          </li>
        </ul>
        <p v-else class="gf-hint">本项目暂无遗失关闭记录。</p>
      </div>
      <template #footer>
        <button type="button" class="gf-btn" @click="lossOpen = false">关闭</button>
        <RouterLink class="gf-btn gf-btn--sm" :to="`/projects?id=${projectId}`">
          去项目工作台看待我确认
        </RouterLink>
      </template>
    </Drawer>

    <EvidencePreviewDialog
      v-model="evidencePreviewOpen"
      :images="evidencePreviewImages"
      :initial-index="evidencePreviewIndex"
    />
  </div>
</template>

<style scoped>
.ins {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  width: 100%;
  max-width: var(--gf-content-max);
  margin: 0 auto;
  padding: var(--gf-space-xl) var(--gf-page-gutter) var(--gf-space-3xl);
}

.ins__steps {
  display: inline-flex;
  align-self: flex-start;
  gap: var(--gf-space-xs);
  padding: 3px;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.ins__step {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  min-height: var(--gf-control-height-sm);
  padding: 4px 12px;
  border: 0;
  border-radius: var(--gf-radius-xs);
  background-color: transparent;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-medium);
}

.ins__step:hover {
  color: var(--gf-color-ink);
}

.ins__step.is-active {
  background-color: var(--gf-color-surface);
  color: var(--gf-color-ink);
  box-shadow: var(--gf-shadow-card);
}

.ins__step-count {
  padding: 0 6px;
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-neutral-bg);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
}

.ins__step.is-active .ins__step-count {
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
}

.ins__state {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--gf-space-md);
}

.ins__close {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.ins__close-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.ins__gates {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

/* Count sits inside the header's gate button; muted so the label stays primary. */
.ins__gate-count {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
}

.ins__gate {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  min-width: 0;
}

.ins__gate-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: var(--gf-icon-size-lg);
  height: var(--gf-icon-size-lg);
  margin-top: 1px;
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.ins__gate.is-ok .ins__gate-icon {
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success);
}

.ins__gate-body {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.ins__gate-label {
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-medium);
  color: var(--gf-color-ink);
}

.ins__gate-detail {
  font-size: var(--gf-text-badge);
  line-height: 1.4;
  color: var(--gf-color-ink-secondary);
  overflow-wrap: anywhere;
}

.ins__close-actions {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
  padding-top: var(--gf-space-sm);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.ins__close-hint {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding-top: var(--gf-space-sm);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  font-size: var(--gf-text-badge);
  line-height: 1.45;
  color: var(--gf-color-ink-secondary);
}

.ins__notice,
.ins__error {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  flex: none;
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  font-size: var(--gf-text-micro);
  line-height: 1.45;
}

.ins__notice {
  border: var(--gf-border-width) solid var(--gf-color-success);
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success-ink);
}

.ins__error {
  border: var(--gf-border-width) solid var(--gf-color-danger);
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.ins__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 440px;
  gap: var(--gf-space-lg);
  align-items: start;
}

.ins__list {
  display: flex;
  flex-direction: column;
  gap: 0;
  min-width: 0;
  padding-right: 0;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  overflow: hidden;
}

.ins__list-group {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.ins__list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.ins__count {
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-regular);
  color: var(--gf-color-ink-secondary);
}

.ins__list-empty {
  padding: var(--gf-space-md);
  border: var(--gf-border-width) dashed var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-sm);
  font-size: var(--gf-text-micro);
  line-height: 1.45;
  color: var(--gf-color-ink-secondary);
}

.ins__items {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.ins__item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
  text-align: left;
  transition: border-color var(--gf-duration-fast) var(--gf-ease-out),
    background-color var(--gf-duration-fast) var(--gf-ease-out);
}

.ins__item:hover {
  border-color: var(--gf-color-hairline-strong);
  background-color: var(--gf-color-surface-soft);
}

.ins__item.is-active {
  border-color: var(--gf-color-primary);
  background-color: var(--gf-color-primary-subtle);
}

.ins__item-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.ins__item-code {
  font-family: var(--gf-font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--gf-text-code);
  color: var(--gf-color-ink);
}

.ins__item-type {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
}

.ins__item-meta {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.ins__lost-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.ins__detail {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  min-width: 0;
}

.ins__detail-head {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.ins__detail-title {
  display: flex;
  align-items: baseline;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
}

.ins__detail-code {
  font-family: var(--gf-font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--gf-text-code);
  color: var(--gf-color-ink-secondary);
}

.ins__detail-badges {
  display: flex;
  align-items: center;
  gap: var(--gf-space-xs);
  flex-wrap: wrap;
}

.ins__detail-meta {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: var(--gf-space-sm) var(--gf-space-lg);
  margin: 0;
}

.ins__detail-meta div {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.ins__detail-meta dt {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-muted);
}

.ins__detail-meta dd {
  margin: 0;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
  overflow-wrap: anywhere;
}

.ins__compare {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr);
  gap: var(--gf-space-lg);
  align-items: start;
}

.ins__baseline {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.ins__cmp-region {
  overflow-x: auto;
  overscroll-behavior: contain;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.ins__cmp-region:focus-visible {
  outline: var(--gf-focus-width) solid var(--gf-color-focus);
  outline-offset: 2px;
}

.ins__cmp {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--gf-text-micro);
}

.ins__cmp caption {
  padding: var(--gf-space-md);
  text-align: left;
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.ins__cmp th,
.ins__cmp td {
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  text-align: left;
  vertical-align: top;
}

.ins__cmp thead th {
  background-color: var(--gf-color-surface-soft);
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-medium);
  color: var(--gf-color-ink-secondary);
  white-space: nowrap;
}

.ins__cmp tbody th {
  font-weight: var(--gf-weight-medium);
  color: var(--gf-color-ink);
  white-space: nowrap;
}

.ins__cmp tbody tr:last-child th,
.ins__cmp tbody tr:last-child td {
  border-bottom: 0;
}

.ins__form {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.ins__tracks {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--gf-space-sm);
  margin: 0;
  padding: 0;
  border: 0;
}

.ins__tracks legend {
  padding: 0;
  margin-bottom: var(--gf-space-xs);
}

.ins__track {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
  cursor: pointer;
}

.ins__track.is-active {
  border-color: var(--gf-color-primary);
  background-color: var(--gf-color-primary-subtle);
}

.ins__track input {
  width: 16px;
  height: 16px;
  margin: 2px 0 0;
  accent-color: var(--gf-color-primary);
}

.ins__track-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.ins__track-title {
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-medium);
  color: var(--gf-color-ink);
}

.ins__track-desc {
  font-size: var(--gf-text-badge);
  line-height: 1.45;
  color: var(--gf-color-ink-secondary);
}

.ins__severity {
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
  margin: 0;
  padding: 0;
  border: 0;
}

.ins__severity legend {
  padding: 0;
  margin-bottom: var(--gf-space-xs);
}

.ins__pill {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
  cursor: pointer;
}

.ins__pill input {
  width: 16px;
  height: 16px;
  margin: 0;
  accent-color: var(--gf-color-primary);
}

.ins__accessory {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  font-size: var(--gf-text-micro);
  line-height: 1.45;
  color: var(--gf-color-ink-secondary);
}

.ins__gaps {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-danger);
}

.ins__record {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.ins__record-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: var(--gf-space-sm) var(--gf-space-lg);
  margin: 0;
}

.ins__record-list div {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.ins__record-list dt {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-muted);
}

.ins__record-list dd {
  margin: 0;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
}

.ins__record-note {
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  font-size: var(--gf-text-micro);
  line-height: 1.5;
  color: var(--gf-color-ink);
}

.ins__closeups {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  max-width: 320px;
}

.ins__actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex: none;
  padding: var(--gf-space-md) 0;
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  background-color: var(--gf-color-canvas);
}

.ins__actions-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.ins__actions-line {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.ins__actions-gaps {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-danger);
}

.ins__submit {
  flex: none;
}

.ins__confirm,
.ins__loss {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  font-size: var(--gf-text-micro);
  line-height: 1.5;
}

.ins__confirm-gates {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.ins__confirm-gates li {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
}

.ins__confirm-gates li.is-ok {
  color: var(--gf-color-success-ink);
}

.ins__loss-list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.ins__loss-list li {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.ins__loss-code {
  font-family: var(--gf-font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--gf-text-code);
  color: var(--gf-color-ink);
}

@media (max-width: 1279px) {
  .ins__compare {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 1023px) {
  .ins {
    height: auto;
    overflow: visible;
    padding-bottom: var(--gf-space-2xl);
  }

  .ins__top {
    position: sticky;
    top: 0;
    z-index: 5;
    padding: var(--gf-space-md) 0;
    background-color: var(--gf-color-canvas);
    border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  }

  .ins__body {
    grid-template-columns: minmax(0, 1fr);
  }

  .ins__list {
    min-width: 0;
    overflow: visible;
    padding-right: 0;
  }

  .ins__detail {
    min-width: 0;
    overflow: visible;
    padding-right: 0;
  }
}

@media (max-width: 767px) {
  .ins {
    padding-top: var(--gf-space-lg);
  }

  /* The sticky closure band has to leave room for the list and the form. */
  .ins__top :deep(.op-head__desc) {
    display: none;
  }

  .ins__close {
    padding: var(--gf-space-md);
  }

  .ins__close-actions {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    align-items: stretch;
  }

  .ins__close-actions .gf-btn {
    width: 100%;
    min-height: var(--gf-control-height-touch);
  }

  .ins__actions {
    position: sticky;
    bottom: 0;
    z-index: 5;
    flex-direction: column;
    align-items: stretch;
    gap: var(--gf-space-sm);
    padding: var(--gf-space-sm) 0 calc(var(--gf-space-sm) + env(safe-area-inset-bottom));
  }

  .ins__actions.is-static {
    position: static;
  }

  .ins__submit {
    width: 100%;
    min-height: var(--gf-control-height-touch);
  }

  .ins__item {
    min-height: var(--gf-control-height-touch);
  }

  .ins__closeups {
    max-width: none;
  }
}

/* ---------- P4 workbench: header receipt, table left, detail right ---------- */

.ins__top {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  flex: none;
}

.ins__receipt {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
  min-height: 32px;
}

.ins__receipt-text {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.ins__list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md) var(--gf-space-lg) var(--gf-space-sm);
}

.ins__list-tools {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
}

.ins__list-count {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.ins__pass-list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  max-height: 40vh;
  overflow: auto;
}

.ins__pass-list li {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  font-size: var(--gf-text-micro);
}

.ins__ack {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  font-size: var(--gf-text-micro);
  cursor: pointer;
}

.ins__ack input {
  width: 16px;
  height: 16px;
  margin-top: 1px;
  accent-color: var(--gf-color-primary);
}

.ins__table-wrap {
  flex: 1 1 auto;
  min-width: 0;
  max-width: 100%;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
}

.ins__table {
  min-width: 620px;
}

.ins__table tbody tr {
  cursor: pointer;
}

.ins__table tbody tr.is-active td {
  background-color: var(--gf-color-primary-subtle);
}

.ins__actions-head {
  text-align: right;
}

.ins__row-actions {
  text-align: right;
  white-space: nowrap;
}

.ins__row-actions .gf-btn + .gf-btn {
  margin-left: var(--gf-space-xs);
}

.ins__compare-wrap {
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
}

.ins__compare-summary {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  min-height: 36px;
  padding: 0 var(--gf-space-md);
  cursor: pointer;
  list-style: none;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.ins__compare-summary::-webkit-details-marker {
  display: none;
}

.ins__compare-wrap[open] .ins__compare-summary {
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.ins__compare-wrap .ins__compare {
  grid-template-columns: minmax(0, 1fr);
  padding: var(--gf-space-md);
}

.ins__compare-hint {
  color: var(--gf-color-ink-muted);
}

.ins__compare-chevron {
  margin-left: auto;
  transition: transform var(--gf-duration-fast) var(--gf-ease-out);
}

.ins__compare-wrap[open] .ins__compare-chevron {
  transform: rotate(180deg);
}

/* ---------- 待收到（原 P9 还库区） ---------- */

.ins__receive {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding-bottom: var(--gf-space-sm);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.ins__receive-body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: var(--gf-space-lg);
  align-items: start;
}

.ins__receive-list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  min-width: 0;
}

.ins__proof {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.ins__proof-title {
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-semibold);
}

.ins__proof-tabs {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--gf-space-xs);
}

.ins__proof-tab {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--gf-space-xs);
  min-height: var(--gf-control-height);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  font-size: var(--gf-text-micro);
  cursor: pointer;
}

.ins__proof-tab.is-active {
  border-color: var(--gf-color-primary);
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
}

.ins__proof-tab input {
  width: 14px;
  height: 14px;
  accent-color: var(--gf-color-primary);
}

.ins__receive-evidence {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.ins__receive-evidence-link {
  padding: 0;
  border: 0;
  background: none;
  font-family: var(--gf-font-mono);
  font-size: inherit;
  color: var(--gf-color-primary-ink);
  text-decoration: underline;
  cursor: pointer;
}

.ins__receive-group {
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  overflow: hidden;
}

.ins__receive-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  background-color: var(--gf-color-surface-soft);
}

.ins__receive-title {
  font-weight: var(--gf-weight-semibold);
}

.ins__receive-count {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.ins__receive-place {
  padding: 1px 6px;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface);
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.ins__receive-input {
  max-width: 260px;
  height: var(--gf-control-height);
}

.ins__receive-table {
  table-layout: fixed;
}

.ins__receive-table td {
  height: 40px;
  white-space: nowrap;
}

.ins__receive-pick {
  width: 44px;
}

.ins__receive-pick input {
  width: 16px;
  height: 16px;
  accent-color: var(--gf-color-primary);
}

.ins__receive-dates {
  width: 210px;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
}

.ins__receive-actions {
  width: 104px;
  text-align: right;
}

.ins__receive-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: var(--gf-space-md);
}

.ins__receive-foot > .gf-hint {
  margin-right: auto;
}

.ins__receive-proof {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  max-width: 320px;
}

/* ---------- 缺件表单 ---------- */

.ins__track-card {
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
}

.ins__track-card.is-active {
  border-color: var(--gf-color-primary);
  background-color: var(--gf-color-primary-subtle);
}

.ins__track-card .ins__track {
  border: 0;
  background-color: transparent;
}

.ins__track-fields {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-md);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  background-color: var(--gf-color-surface);
}

.ins__missing {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  margin-bottom: var(--gf-space-sm);
}

.ins__missing li {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-xs) var(--gf-space-sm);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-xs);
}

.ins__missing-name {
  min-width: 96px;
  font-weight: var(--gf-weight-medium);
}

.ins__missing-qty {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.ins__missing-input {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.ins__missing-input .gf-input {
  width: 72px;
  height: var(--gf-control-height);
}

@media (max-width: 1023px) {
  .ins__receive-body {
    grid-template-columns: minmax(0, 1fr);
  }

  .ins__proof {
    min-width: 0;
  }

  .ins__receive-group {
    overflow-x: auto;
    overscroll-behavior-x: contain;
  }

  .ins__receive-table {
    min-width: 520px;
  }
}
</style>
