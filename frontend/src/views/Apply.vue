<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import Drawer from '@/components/Drawer.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import DateRangeField from '@/components/forms/DateRangeField.vue'
import MemberPicker from '@/components/forms/MemberPicker.vue'
import { isImeComposing } from '@/components/operations/imeEnter'
import { useNarrow } from '@/components/operations/useNarrow'
import AiSuggestionPanel from '@/components/projects/AiSuggestionPanel.vue'
import ConfirmDialog from '@/components/projects/ConfirmDialog.vue'
import {
  ApiError,
  createProject,
  getProject,
  listAccounts,
  listAssets,
  listProjects,
  resubmitRequest,
  submitProjectApplication,
  submitSupplementRequest,
  suggest,
  toApiError,
  updatePendingRequest,
} from '@/api'
import { useResource } from '@/composables/useResource'
import { useAiSettingsStore } from '@/stores/aiSettings'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type {
  AssetView,
  Batch,
  GateItem,
  LineStatus,
  Project,
  ProjectDetail,
  Suggestion,
  User,
} from '@/types/entities'
import {
  CATEGORY_LABELS,
  PHYSICAL_STATUS_LABELS,
  PHYSICAL_STATUS_TONE,
  PROJECT_STATUS_LABELS,
} from '@/types/labels'
import type { StateVariant } from '@/types/ui'
import { isConflictError } from '@/utils/errorCopy'
import { formatDateRange, isIsoDate } from '@/utils/format'

type AiState = 'idle' | 'loading' | 'success' | 'empty' | 'error' | 'timeout' | 'quota'
type Field = 'name' | 'start' | 'end'
type FilterValue = 'all' | 'selected' | 'unselected'

interface ApplyPayload {
  target: Project | null
  detail: ProjectDetail | null
  assets: AssetView[]
  details: ProjectDetail[]
  accounts: User[]
}

interface ApplyForm {
  name: string
  start: string
  end: string
  subject: string
  scene: string
  description: string
}

interface Notice {
  tone: 'success' | 'danger'
  text: string
  next?: string
}

interface RawConflict {
  instanceId: string
  projectName: string
  kind: string
  start: string
  end: string
}

interface ConflictHit {
  instanceId: string
  assetCode: string
  projectName: string
  kind: string
  start: string
  end: string
  earliest: string
}

const ACTIVE_LINE_STATUSES: ReadonlyArray<LineStatus> = [
  'pending_review',
  'awaiting_confirmation',
  'ready_for_checkout',
  'checked_out',
  'awaiting_inspection',
]

const auth = useAuthStore()
const ui = useUiStore()
const aiSettings = useAiSettingsStore()
const route = useRoute()
const router = useRouter()

const mode = computed(() =>
  typeof route.query.mode === 'string' && route.query.mode ? route.query.mode : 'create',
)
const requestedRequestId = computed(() =>
  typeof route.query.request === 'string' ? route.query.request : '',
)

async function fetchApply(): Promise<ApplyPayload> {
  const currentUser = auth.currentUser
  if (currentUser?.system_role === 'system_admin') {
    throw new ApiError('FORBIDDEN', '系统管理员仅管理账号与角色，不能发起立项或借用申请')
  }
  const projects = await listProjects({ role: 'all' })
  const requested = typeof route.query.project === 'string' ? route.query.project : ''

  let target: Project | null = null
  if (requested) {
    target = projects.find((project) => project.project_id === requested) ?? null
    if (!target) throw new ApiError('NOT_FOUND', `项目 ${requested} 不存在`)
  } else if (mode.value !== 'new') {
    target =
      projects.find(
        (project) =>
          project.equipment_lead_id === currentUser?.user_id &&
          project.project_status === 'draft',
      ) ?? null
  }

  const otherIds = projects
    .filter((project) => project.project_id !== target?.project_id)
    .map((project) => project.project_id)
  const othersPromise = Promise.allSettled(otherIds.map((id) => getProject(id)))

  const [detail, assets, accounts] = await Promise.all([
    target ? getProject(target.project_id) : Promise.resolve(null),
    listAssets(),
    listAccounts(),
  ])
  const otherResults = await othersPromise
  const details: ProjectDetail[] = detail ? [detail] : []
  for (const result of otherResults) {
    if (result.status === 'fulfilled') details.push(result.value)
  }

  return { target, detail, assets, details, accounts }
}

const {
  data: payload,
  error,
  pending,
  skeleton,
  empty,
  load,
  ready,
} = useResource(fetchApply, {
  emptyWhen: (value) => value.assets.length === 0 && value.target === null && mode.value !== 'new',
})

const target = computed<Project | null>(() => payload.value?.target ?? null)
const detail = computed<ProjectDetail | null>(() => payload.value?.detail ?? null)
const assets = computed<AssetView[]>(() => payload.value?.assets ?? [])
const otherDetails = computed<ProjectDetail[]>(() => payload.value?.details ?? [])
const accounts = computed<User[]>(() => payload.value?.accounts ?? [])
const isNewProject = computed(() => target.value === null && !auth.isAdmin)

const targetBatch = computed<Batch | null>(() => {
  const batches = detail.value?.batches ?? []
  if (requestedRequestId.value) {
    return batches.find((batch) => batch.request.request_id === requestedRequestId.value) ?? null
  }
  if (mode.value === 'edit') {
    return batches.find((batch) => batch.request.request_status === 'pending_approval') ?? null
  }
  if (mode.value === 'append') {
    return (
      batches.find(
        (batch) =>
          batch.request.request_type === 'supplement' && batch.request.request_status === 'draft',
      ) ?? null
    )
  }
  return batches.find((batch) => batch.request.request_status === 'draft') ?? null
})

const hasOtherPending = computed(() =>
  Boolean(
    detail.value?.batches.some(
      (batch) =>
        batch.request.request_status === 'pending_approval' &&
        batch.request.request_id !== targetBatch.value?.request.request_id,
    ),
  ),
)

const isAppendMode = computed(() => !isNewProject.value && mode.value === 'append')
const isPendingEditMode = computed(
  () =>
    !isNewProject.value &&
    mode.value === 'edit' &&
    targetBatch.value?.request.request_status === 'pending_approval',
)

const leadName = computed(() => {
  if (isNewProject.value) return auth.currentUser?.display_name ?? '—'
  const leadId = target.value?.equipment_lead_id
  if (!leadId) return '—'
  return accounts.value.find((user) => user.user_id === leadId)?.display_name ?? leadId
})

const isLead = computed(() =>
  isNewProject.value
    ? !auth.isAdmin
    : target.value?.equipment_lead_id === auth.currentUser?.user_id,
)
const isDraftTarget = computed(() => target.value?.project_status === 'draft')
const isReadonly = computed(() => {
  if (auth.isAdmin) return true
  if (isNewProject.value) return false
  if (!isLead.value) return true
  if (isAppendMode.value) {
    return target.value?.project_status !== 'active' || hasOtherPending.value
  }
  if (mode.value === 'edit') {
    return !isPendingEditMode.value
  }
  return mode.value !== 'create' || !isDraftTarget.value
})
const isMetaReadonly = computed(() => isReadonly.value || isAppendMode.value || isPendingEditMode.value)

const readonlyReason = computed(() => {
  if (isNewProject.value && !auth.isAdmin) return ''
  if (!isLead.value) {
    return '你不是本项目设备负责人：本页仅供查看，需要调整清单请联系负责人。'
  }
  if (isAppendMode.value) {
    if (target.value?.project_status !== 'active') {
      return `项目当前为「${
        target.value ? PROJECT_STATUS_LABELS[target.value.project_status] : '—'
      }」，只有活跃项目可以发起追加申请。`
    }
    if (hasOtherPending.value) {
      return '本项目已有待审批申请，请等待当前批次处理完毕或直接修改当前待审批单。'
    }
    return ''
  }
  if (mode.value === 'edit') {
    return isPendingEditMode.value
      ? ''
      : '当前批次已不在待审批状态，不能按待审单直接修改。'
  }
  if (mode.value !== 'create') {
    return '当前为查看状态，提交已关闭；需要新建立项申请时，请从项目工作台进入填报页。'
  }
  if (!isDraftTarget.value) {
    return `项目当前为「${
      target.value ? PROJECT_STATUS_LABELS[target.value.project_status] : '—'
    }」，只有草稿项目可以填报；可在项目工作台跟踪审批与借还进度。`
  }
  return ''
})

const form = reactive<ApplyForm>({
  name: '',
  start: '',
  end: '',
  subject: '',
  scene: '',
  description: '',
})

/** Optional participants; the lead is shown separately and never stored here. */
const memberIds = ref<string[]>([])

const selectedIds = ref<string[]>([])
const selectedSet = computed(() => new Set(selectedIds.value))
const filter = ref<FilterValue>('all')
/** Single-select category filter; empty string means all categories. */
const selectedCategory = ref<string>('')
const searchQuery = ref('')

function matchesSearch(asset: AssetView, q: string): boolean {
  return (
    asset.asset_code.toLowerCase().includes(q) ||
    asset.type_name.toLowerCase().includes(q) ||
    asset.serial_number.toLowerCase().includes(q) ||
    asset.storage_location.toLowerCase().includes(q)
  )
}

const searchMatchedAssets = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  return q ? assets.value.filter((asset) => matchesSearch(asset, q)) : assets.value
})

const categoryOptions = computed(() => {
  const codes = [...new Set(assets.value.map((asset) => asset.category_code))]
  const counts = new Map<string, number>()
  for (const asset of searchMatchedAssets.value) {
    counts.set(asset.category_code, (counts.get(asset.category_code) ?? 0) + 1)
  }
  return codes.map((code) => ({
    code,
    label: CATEGORY_LABELS[code as keyof typeof CATEGORY_LABELS] ?? code,
    count: counts.get(code) ?? 0,
  }))
})

function inCategory(asset: AssetView): boolean {
  return !selectedCategory.value || asset.category_code === selectedCategory.value
}

function isSelected(asset: AssetView): boolean {
  return selectedSet.value.has(asset.instance_id)
}

function isSelectable(asset: AssetView): boolean {
  return asset.physical_status === 'available'
}

function toggle(asset: AssetView): void {
  if (isReadonly.value) return
  if (isSelected(asset)) {
    selectedIds.value = selectedIds.value.filter((id) => id !== asset.instance_id)
    return
  }
  if (!isSelectable(asset)) return
  selectedIds.value = [...selectedIds.value, asset.instance_id]
}

const selectedAssets = computed(() => assets.value.filter((asset) => isSelected(asset)))
const selectedCategoryCount = computed(
  () => new Set(selectedAssets.value.map((asset) => asset.category_code)).size,
)

const filterOptions = computed(() => {
  const inCat = searchMatchedAssets.value.filter(inCategory)
  const selectedInCat = inCat.filter((asset) => isSelected(asset)).length
  return [
    { value: 'all' as const, label: '全部', count: inCat.length },
    { value: 'selected' as const, label: '仅看已选', count: selectedInCat },
    { value: 'unselected' as const, label: '未选设备', count: inCat.length - selectedInCat },
  ]
})

const visibleAssets = computed(() => {
  const base = searchMatchedAssets.value.filter(inCategory)
  if (filter.value === 'selected') return base.filter((asset) => isSelected(asset))
  if (filter.value === 'unselected') return base.filter((asset) => !isSelected(asset))
  return base
})

const today = computed(() => ui.today)
const datesValid = computed(
  () =>
    Boolean(
      form.start &&
        form.end &&
        isIsoDate(form.start) &&
        isIsoDate(form.end) &&
        form.start >= today.value &&
        form.end >= form.start,
    ),
)
const dateLabel = computed(() =>
  form.start && form.end ? `${form.start} → ${form.end}` : '未填写档期',
)
const dateDetail = computed(() => {
  if (!form.start || !form.end) return '请选择借用档期。'
  if (form.start < today.value) return `开始日期不能早于今天（${today.value}）。`
  if (form.end < form.start) return `结束日期不能早于开始日期（${form.start}）。`
  return `${form.start} → ${form.end}`
})

function overlaps(aStart: string, aEnd: string, bStart: string, bEnd: string): boolean {
  return aStart <= bEnd && bStart <= aEnd
}

function addDays(value: string, days: number): string {
  const parts = value.split('-').map(Number)
  const year = parts[0]
  const month = parts[1]
  const day = parts[2]
  if (!year || !month || !day) return value
  const stamp = Date.UTC(year, month - 1, day) + days * 86400000
  const next = new Date(stamp)
  return `${next.getUTCFullYear()}-${String(next.getUTCMonth() + 1).padStart(2, '0')}-${String(
    next.getUTCDate(),
  ).padStart(2, '0')}`
}

/** 收集给定实例集合在当前所选档期内与其他项目有效占用重叠的记录。 */
function collectRawConflicts(ids: ReadonlySet<string>): RawConflict[] {
  const raw: RawConflict[] = []
  for (const projectDetail of otherDetails.value) {
    for (const batch of projectDetail.batches) {
      if (batch.request.request_id === targetBatch.value?.request.request_id) continue
      if (['draft', 'cancelled', 'rejected'].includes(batch.request.request_status)) continue
      for (const line of batch.lines) {
        if (!ids.has(line.instance_id)) continue
        if (!ACTIVE_LINE_STATUSES.includes(line.line_status)) continue
        if (!overlaps(form.start, form.end, line.planned_start, line.planned_end)) continue
        raw.push({
          instanceId: line.instance_id,
          projectName: projectDetail.project.name,
          kind:
            batch.request.request_status === 'pending_approval'
              ? '待审批申请'
              : '已批准占用',
          start: line.planned_start,
          end: line.planned_end,
        })
      }
    }
  }
  return raw
}

/** 指定实例在已填档期内是否与其它项目的有效占用冲突（与列表行内「档期冲突」判定同源）。 */
function hasScheduleConflict(instanceId: string): boolean {
  if (!datesValid.value) return false
  return collectRawConflicts(new Set([instanceId])).length > 0
}

const conflictHits = computed<ConflictHit[]>(() => {
  if (!datesValid.value || selectedIds.value.length === 0) return []
  const codeOf = new Map(assets.value.map((asset) => [asset.instance_id, asset.asset_code]))
  const raw = collectRawConflicts(new Set(selectedIds.value))

  const grouped = new Map<string, RawConflict[]>()
  for (const hit of raw) {
    const list = grouped.get(hit.instanceId)
    if (list) list.push(hit)
    else grouped.set(hit.instanceId, [hit])
  }

  return [...grouped.entries()].map(([instanceId, hits]) => {
    const starts = hits.map((hit) => hit.start).sort()
    const ends = hits.map((hit) => hit.end).sort()
    const start = starts[0] ?? ''
    const end = ends[ends.length - 1] ?? ''
    return {
      instanceId,
      assetCode: codeOf.get(instanceId) ?? instanceId,
      projectName: [...new Set(hits.map((hit) => hit.projectName))].join('、'),
      kind: [...new Set(hits.map((hit) => hit.kind))].join(' / '),
      start,
      end,
      earliest: addDays(end, 1),
    }
  })
})

const conflictMap = computed(
  () => new Map(conflictHits.value.map((hit) => [hit.instanceId, hit])),
)

function conflictFor(asset: AssetView): ConflictHit | null {
  return conflictMap.value.get(asset.instance_id) ?? null
}

function conflictTitle(asset: AssetView): string {
  const hit = conflictFor(asset)
  if (!hit) return ''
  return (
    hit.projectName +
    ' · ' +
    hit.start +
    ' → ' +
    hit.end +
    '（' +
    hit.kind +
    '）；最早 ' +
    hit.earliest +
    ' 起可用'
  )
}

const unavailableSelected = computed(() =>
  selectedAssets.value.filter((asset) => asset.physical_status !== 'available'),
)

interface CompatibilityHint {
  id: string
  tone: 'danger' | 'warning'
  text: string
}

const compatibilityHints = computed<CompatibilityHint[]>(() => {
  const hints: CompatibilityHint[] = []
  const cameras = selectedAssets.value.filter((asset) => asset.category_code === 'CAM')
  const lenses = selectedAssets.value.filter((asset) => asset.category_code === 'LEN')
  const batteries = selectedAssets.value.filter((asset) => asset.category_code === 'BAT')

  for (const cam of cameras) {
    const camSpecs = cam.structured_specs
    if (!camSpecs || camSpecs.kind !== 'CAM') {
      hints.push({
        id: `cam-unknown-${cam.instance_id}`,
        tone: 'warning',
        text: `${cam.asset_code}（${cam.type_name}）缺少结构化能力规格，请人工核查帧率与卡口。`,
      })
      continue
    }
    if (!camSpecs.video_modes_complete) {
      hints.push({
        id: `cam-modes-${cam.instance_id}`,
        tone: 'warning',
        text: `${cam.asset_code}（${cam.type_name}）视频模式列表未确认完整，高帧率需求请人工核对。`,
      })
    }
    for (const len of lenses) {
      const lenSpecs = len.structured_specs
      const lenMount = lenSpecs?.kind === 'LEN' ? lenSpecs.mount : null
      if (!camSpecs.lens_mount || !lenMount) {
        hints.push({
          id: `len-unknown-${cam.instance_id}-${len.instance_id}`,
          tone: 'warning',
          text: `${cam.asset_code} 与 ${len.asset_code} 存在未录入完整的卡口参数，请人工确认是否可直连。`,
        })
      } else if (camSpecs.lens_mount.toUpperCase() !== lenMount.toUpperCase()) {
        hints.push({
          id: `len-mismatch-${cam.instance_id}-${len.instance_id}`,
          tone: 'danger',
          text: `卡口不兼容：${cam.asset_code} 为 ${camSpecs.lens_mount} 卡口，${len.asset_code} 为 ${lenMount} 卡口（不可直连，需自备转接环）。`,
        })
      }
    }
    for (const bat of batteries) {
      const batSpecs = bat.structured_specs
      const batModel = batSpecs?.kind === 'BAT' ? batSpecs.battery_model : null
      if (!camSpecs.battery_model || !batModel) {
        hints.push({
          id: `bat-unknown-${cam.instance_id}-${bat.instance_id}`,
          tone: 'warning',
          text: `${cam.asset_code} 或 ${bat.asset_code} 的电池型号规格未录入完整，请人工核对。`,
        })
      } else if (camSpecs.battery_model.toUpperCase() !== batModel.toUpperCase()) {
        hints.push({
          id: `bat-mismatch-${cam.instance_id}-${bat.instance_id}`,
          tone: 'danger',
          text: `电池不兼容：${cam.asset_code} 需 ${camSpecs.battery_model}，${bat.asset_code} 为 ${batModel}。`,
        })
      }
    }
  }
  return hints
})

const gateItems = computed<GateItem[]>(() => [
  {
    key: 'conflict',
    label: '档期零冲突',
    ok: conflictHits.value.length === 0,
    detail: !datesValid.value
      ? '档期未填写完整，无法检查冲突'
      : selectedIds.value.length === 0
        ? '尚未选择实例；先勾选设备再检查冲突'
        : conflictHits.value.length > 0
          ? `有 ${conflictHits.value.length} 件设备档期冲突：${conflictHits.value
              .map((hit) => hit.assetCode)
              .join('、')}；请更换实例或调整档期`
          : '已选实例与现有占用不重叠',
  },
  {
    key: 'empty',
    label: '清单非空',
    ok: selectedIds.value.length > 0,
    detail:
      selectedIds.value.length > 0
        ? `已选 ${selectedIds.value.length} 个实例（${selectedCategoryCount.value} 类）`
        : '至少选择一件设备才能提交',
  },
  {
    key: 'dates',
    label: '档期合法',
    ok: datesValid.value,
    detail: dateDetail.value,
  },
  {
    key: 'available',
    label: '实例可使用',
    ok: unavailableSelected.value.length === 0,
    detail:
      selectedIds.value.length === 0
        ? '尚未选择实例；先勾选设备再校验'
        : unavailableSelected.value.length === 0
          ? '全部已选实例当前为可使用'
          : `${unavailableSelected.value
            .map(
              (asset) =>
                `${asset.asset_code} 当前为${PHYSICAL_STATUS_LABELS[asset.physical_status]}`,
            )
            .join('；')}，暂不可借用`,
  },
])

const gatesOk = computed(() => gateItems.value.every((item) => item.ok))
const failedGates = computed(() => gateItems.value.filter((item) => !item.ok).length)

const touched = reactive<Record<Field, boolean>>({
  name: false,
  start: false,
  end: false,
})

const errors = computed<Record<Field, string>>(() => {
  const result: Record<Field, string> = {
    name: '',
    start: '',
    end: '',
  }
  const name = form.name.trim()
  if (name.length < 2) {
    result.name = '项目名至少 2 个字：写清拍摄主题，便于在列表中识别。'
  } else if (name.length > 40) {
    result.name = '项目名最多 40 个字：保留核心主题，细节写进拍摄描述。'
  }

  if (!form.start) {
    result.start = '请选择开始日期。'
  } else if (form.start < today.value) {
    result.start = `开始日期不能早于今天（${today.value}）。`
  }

  if (!form.end) {
    result.end = '请选择结束日期。'
  } else if (form.start && form.end < form.start) {
    result.end = `结束日期不能早于开始日期（${form.start}）。`
  }

  return result
})

const formValid = computed(() => Object.values(errors.value).every((value) => !value))
const firstError = computed(() => Object.values(errors.value).find((value) => value) ?? '')

function showError(field: Field): boolean {
  return touched[field] && Boolean(errors.value[field])
}

function markAllTouched(): void {
  touched.name = true
  touched.start = true
  touched.end = true
}

const dateErrorText = computed(() =>
  [showError('start') ? errors.value.start : '', showError('end') ? errors.value.end : '']
    .filter(Boolean)
    .join(' '),
)

function onDateStartUpdate(value: string | null): void {
  form.start = value ?? ''
  touched.start = true
}

function onDateEndUpdate(value: string | null): void {
  form.end = value ?? ''
  touched.end = true
}

function onDateClear(): void {
  form.start = ''
  form.end = ''
  touched.start = true
  touched.end = true
}

function onEnter(event: KeyboardEvent): void {
  if (isImeComposing(event)) {
    event.preventDefault()
  }
}

const submitOpen = ref(false)
const submitted = ref(false)
const submittedRequestId = ref('')
const createdProjectId = ref('')
const submitting = ref(false)
const submitNotice = ref<Notice | null>(null)
let redirectTimer: ReturnType<typeof setTimeout> | null = null

watch(
  () => [form.name, form.start, form.end],
  () => {
    if (submitNotice.value?.tone === 'danger') submitNotice.value = null
  },
)

const canSubmit = computed(
  () =>
    Boolean(
      !isReadonly.value &&
        formValid.value &&
        gatesOk.value &&
        !submitted.value &&
        !submitting.value,
    ),
)

const submitLabel = computed(() => {
  if (submitting.value) return '提交中…'
  if (submitted.value) return '已提交，等待审批'
  if (isPendingEditMode.value) return '保存修改并重置核查'
  if (isAppendMode.value) return '提交追加申请'
  return '提交审批'
})

const submitReason = computed(() => {
  if (readonlyReason.value) return readonlyReason.value
  if (submitting.value) return '正在提交并校验全量档期冲突，请稍候…'
  if (submitted.value) {
    return `${submittedRequestId.value || '本申请'} 已提交，等待设备库管理员审批。`
  }
  if (!formValid.value) return `请先修正表单：${firstError.value}`
  if (!gatesOk.value) return `还有 ${failedGates.value} 项提交条件未满足；按上方清单逐条修正。`
  return '提交条件已满足，可以提交。'
})

function applicationNote(): string {
  const parts: string[] = []
  if (form.subject.trim()) parts.push('题材：' + form.subject.trim())
  if (form.scene.trim()) parts.push('场景：' + form.scene.trim())
  return parts.join('；')
}

function submitNext(code: string): string {
  if (code === 'GATE_CONFLICT') return '按行内冲突提示更换实例或调整档期，然后重新提交。'
  if (code === 'GATE_AVAILABILITY') return '换用当前可使用的实例，或先在资产台账处理异常。'
  if (code === 'PROJECT_STATE_INVALID' || code === 'BATCH_STATE_INVALID') {
    return '回到项目工作台刷新状态，确认项目仍为草稿后再试。'
  }
  if (code === 'GATE_EMPTY') return '至少勾选一件设备后重新提交。'
  if (code === 'FORM_INVALID') return '请检查必填项与借用档期（开始日期不能早于今天），修正后重新提交。'
  return '检查网络后重试；已填内容会保留。'
}

function onSubmit(): void {
  markAllTouched()
  if (isReadonly.value || submitted.value || submitting.value) return
  if (!formValid.value || !gatesOk.value) {
    submitNotice.value = {
      tone: 'danger',
      text: formValid.value
        ? `还有 ${failedGates.value} 项提交条件未满足。`
        : '表单还有错误，请按字段说明修正。',
      next: formValid.value ? '按「提交条件」清单逐条处理。' : firstError.value,
    }
    return
  }
  submitOpen.value = true
}

async function confirmSubmit(): Promise<void> {
  if (submitting.value || isReadonly.value) return
  submitOpen.value = false
  submitting.value = true
  submitNotice.value = null
  try {
    let redirectProjectId = target.value?.project_id ?? ''
    let resultRequestId = ''
    let successText = ''

    if (isNewProject.value) {
      let projectId = createdProjectId.value
      let projectCode = createdProjectId.value
      if (!projectId) {
        const created = await createProject({
          name: form.name,
          planned_start: form.start,
          planned_end: form.end,
          description: form.description,
          member_ids: [...memberIds.value],
        })
        projectId = created.project_id
        projectCode = created.project_code
        createdProjectId.value = created.project_id
      }
      redirectProjectId = projectId
      const result = await submitProjectApplication({
        project_id: projectId,
        name: form.name,
        planned_start: form.start,
        planned_end: form.end,
        description: form.description,
        instance_ids: [...selectedIds.value],
        member_ids: [...memberIds.value],
        application_note: applicationNote(),
      })
      resultRequestId = result.request_id
      successText = `已新建项目 ${projectCode} 并提交 ${result.request_id}，等待审批。`
    } else if (isPendingEditMode.value && targetBatch.value && target.value) {
      const updated = await updatePendingRequest(targetBatch.value.request.request_id, {
        expected_version: targetBatch.value.request.version,
        planned_start: form.start,
        planned_end: form.end,
        instance_ids: [...selectedIds.value],
        application_note: applicationNote(),
      })
      resultRequestId = updated.request.request_id
      successText = `已保存 ${resultRequestId} 修改（v${updated.request.version}），受影响明细已重置为待核查。`
    } else if (isAppendMode.value && target.value) {
      if (targetBatch.value && targetBatch.value.request.request_status === 'draft') {
        await resubmitRequest(targetBatch.value.request.request_id, {
          expected_version: targetBatch.value.request.version,
          planned_start: form.start,
          planned_end: form.end,
          instance_ids: [...selectedIds.value],
          application_note: applicationNote(),
        })
        resultRequestId = targetBatch.value.request.request_id
        successText = `已按原编号 ${resultRequestId} 重新提交追加申请，项目保持「活跃」。`
      } else {
        const result = await submitSupplementRequest({
          project_id: target.value.project_id,
          planned_start: form.start,
          planned_end: form.end,
          instance_ids: [...selectedIds.value],
          application_note: applicationNote(),
        })
        resultRequestId = result.request_id
        successText = `已提交追加申请 ${result.request_id}，项目保持「活跃」，等待管理员审批。`
      }
    } else if (target.value) {
      const result = await submitProjectApplication({
        project_id: target.value.project_id,
        request_id: targetBatch.value?.request.request_id || submittedRequestId.value || undefined,
        name: form.name,
        planned_start: form.start,
        planned_end: form.end,
        description: form.description,
        instance_ids: [...selectedIds.value],
        member_ids: [...memberIds.value],
        application_note: applicationNote(),
      })
      resultRequestId = result.request_id
      successText = `已提交 ${result.request_id}，项目转为「待审批」。`
    }

    submitted.value = true
    submittedRequestId.value = resultRequestId
    submitNotice.value = {
      tone: 'success',
      text: successText,
      next: '管理员批准前不生成有效预约；正在返回项目工作台查看状态…',
    }
    if (redirectTimer !== null) clearTimeout(redirectTimer)
    redirectTimer = setTimeout(() => {
      redirectTimer = null
      void router.push({ path: '/projects', query: { id: redirectProjectId } })
    }, 900)
  } catch (caught) {
    const apiError = toApiError(caught)
    submitNotice.value = {
      tone: 'danger',
      text: apiError.message,
      next: submitNext(apiError.code),
    }
    if (isConflictError(apiError)) {
      initializedKey.value = ''
      void load()
    }
  } finally {
    submitting.value = false
  }
}

const aiState = ref<AiState>('idle')
const aiSuggestions = ref<Suggestion[]>([])
const aiAdopted = ref<string[]>([])
const aiIgnored = ref<string[]>([])
const aiNotice = ref('')
const aiInput = computed(() =>
  [form.subject.trim(), form.scene.trim(), form.description.trim()].filter(Boolean).join('；'),
)
const aiCanGenerate = computed(() => aiInput.value.length >= 4)
const aiOpen = ref(false)
const aiSettingsOpen = ref(false)
let aiToken = 0

async function runSuggest(): Promise<void> {
  if (isReadonly.value) return
  if (!aiCanGenerate.value) {
    aiNotice.value = '先填写拍摄描述，再生成建议。'
    aiState.value = 'idle'
    return
  }
  const token = ++aiToken
  aiState.value = 'loading'
  aiSuggestions.value = []
  aiAdopted.value = []
  aiIgnored.value = []
  aiNotice.value = ''
  try {
    const gateway = aiSettings.settings
    const result = await suggest(aiInput.value, target.value?.project_id, {
      ...(gateway.apiKey.trim() ? { api_key: gateway.apiKey } : {}),
      ...(gateway.baseUrl.trim() ? { base_url: gateway.baseUrl } : {}),
      ...(gateway.model.trim() ? { model: gateway.model } : {}),
    })
    if (token !== aiToken) return
    aiSuggestions.value = result.suggestions
    if (result.degraded && result.degrade_reason) {
      aiNotice.value = result.degrade_reason
    }
    aiState.value = result.suggestions.length > 0 ? 'success' : 'empty'
  } catch (caught) {
    if (token !== aiToken) return
    const apiError = toApiError(caught)
    aiNotice.value = apiError.message
    if (apiError.code === 'AI_TIMEOUT') aiState.value = 'timeout'
    else if (apiError.code === 'AI_QUOTA_EXCEEDED') aiState.value = 'quota'
    else if (apiError.code === 'AI_KEY_REQUIRED') {
      aiState.value = 'error'
      aiSettingsOpen.value = true
    }
    else aiState.value = 'error'
  }
}

function cancelAi(): void {
  aiToken += 1
  aiState.value = 'idle'
  aiNotice.value = ''
}

function retryAi(): void {
  void runSuggest()
}

function applyDemo(value: string): void {
  if (isReadonly.value) return
  if (!['success', 'loading', 'empty', 'error', 'timeout', 'quota'].includes(value)) return
  aiNotice.value = ''
  if (value === 'success') {
    void runSuggest()
    return
  }
  aiToken += 1
  aiSuggestions.value = []
  aiAdopted.value = []
  aiIgnored.value = []
  aiState.value = value as AiState
}

// 六态由开发开关写入 ui.aiDemoState；本页沿用原 applyDemo 流程消费：
// 成功态跑真实建议，其余态直接呈现对应状态。
watch(
  () => ui.aiDemoState,
  (value) => {
    if (isReadonly.value) return
    applyDemo(value)
  },
)

function adoptSuggestion(id: string): void {
  if (isReadonly.value) return
  const suggestion = aiSuggestions.value.find((item) => item.suggestion_id === id)
  if (!suggestion) return
  if (!suggestion.matched) {
    aiNotice.value = '这条建议没有匹配到台账型号；请在右侧清单手动选择。'
    return
  }
  if (suggestion.compatibility === 'mismatch') {
    aiNotice.value = '这条建议与所选机位规格不兼容，请在右侧清单手动核对替换。'
    return
  }
  if (suggestion.compatibility === 'unknown') {
    aiNotice.value = '这条建议兼容性未核实，禁止一键采纳；请在右侧清单手动确认。'
    return
  }
  if (suggestion.category_code === 'BAT' || suggestion.category_code === 'DAT') {
    aiNotice.value = '配件仅作防漏提示：请在右侧清单手动勾选电池 / 存储卡。'
    return
  }
  if (!datesValid.value) {
    aiNotice.value = '请先选好借用档期，再采纳建议：只会加入档期不冲突的实例。'
    return
  }
  const available = assets.value.filter(
    (asset) =>
      asset.type_id === suggestion.type_id &&
      asset.physical_status === 'available' &&
      !isSelected(asset),
  )
  const conflictFree = available.filter((asset) => !hasScheduleConflict(asset.instance_id))
  const conflictCount = available.length - conflictFree.length
  const candidates = conflictFree.slice(0, Math.max(1, suggestion.quantity))
  if (candidates.length === 0) {
    aiNotice.value =
      conflictCount > 0
        ? `没有可用的 ${suggestion.type_name} 实例：同型号可用实例在所选档期内都有档期冲突，请调整档期或手动选择其他型号。`
        : `没有可用的 ${suggestion.type_name} 实例；请更换型号或调整档期。`
    return
  }
  selectedIds.value = [...selectedIds.value, ...candidates.map((asset) => asset.instance_id)]
  aiAdopted.value = [...aiAdopted.value, suggestion.suggestion_id]
  const notes: string[] = []
  if (candidates.length < suggestion.quantity) {
    notes.push(
      conflictCount > 0
        ? `建议 ${suggestion.quantity} 个，仅 ${candidates.length} 个档期不冲突`
        : `建议 ${suggestion.quantity} 个，可用不足`,
    )
  } else if (conflictCount > 0) {
    notes.push(`已跳过 ${conflictCount} 个档期冲突实例`)
  }
  aiNotice.value = `已采纳 ${candidates.length} 个 ${suggestion.type_name} 实例${
    notes.length > 0 ? `（${notes.join('；')}）` : ''
  }。`
}

function modifySuggestion(id: string): void {
  if (isReadonly.value) return
  const suggestion = aiSuggestions.value.find((item) => item.suggestion_id === id)
  if (!suggestion) return
  aiNotice.value = `已转为手动修改 ${suggestion.type_name}：在右侧清单勾选具体实例。`
  filter.value = 'all'
  void nextTick(() => tableRegion.value?.focus())
}

function ignoreSuggestion(id: string): void {
  if (isReadonly.value) return
  if (!aiIgnored.value.includes(id)) aiIgnored.value = [...aiIgnored.value, id]
}

const tableRegion = ref<HTMLElement | null>(null)

function manualSelect(): void {
  if (isReadonly.value) return
  aiToken += 1
  if (aiState.value === 'loading') aiState.value = 'idle'
  aiNotice.value = '已切换到手动选择：在右侧清单勾选具体实例。'
  filter.value = 'all'
  void nextTick(() => tableRegion.value?.focus())
}

const initializedKey = ref('')

watch(
  () => [payload.value, auth.currentUser?.user_id] as const,
  ([current, userId]) => {
    if (!current) {
      initializedKey.value = ''
      return
    }
    const key = `${userId ?? ''}:${current.target?.project_id ?? 'NEW'}:${mode.value}:${requestedRequestId.value}`
    if (initializedKey.value === key) return
    initializedKey.value = key
    createdProjectId.value = ''

    if (!current.target) {
      form.name = ''
      form.start = today.value
      form.end = addDays(today.value, 2)
      form.subject = ''
      form.scene = ''
      form.description = ''
      memberIds.value = []
      selectedIds.value = []
    } else {
      const batch = targetBatch.value
      const activeBatchLines =
        batch?.lines.filter((line) => line.line_status !== 'cancelled') ?? []
      form.name = current.target.name
      form.start = isAppendMode.value
        ? (activeBatchLines[0]?.planned_start ?? today.value)
        : (activeBatchLines[0]?.planned_start ?? current.target.planned_start)
      form.end = isAppendMode.value
        ? (activeBatchLines[0]?.planned_end ?? current.target.planned_end)
        : (activeBatchLines[0]?.planned_end ?? current.target.planned_end)
      form.subject = ''
      form.scene = ''
      form.description = current.target.description
      memberIds.value = (current.detail?.members ?? [])
        .filter((member) => member.member_role === 'participant')
        .map((member) => member.user_id)
      const validIds = new Set(current.assets.map((asset) => asset.instance_id))
      selectedIds.value = activeBatchLines
        .map((line) => line.instance_id)
        .filter((id) => validIds.has(id))
    }

    filter.value = 'all'
    aiState.value = 'idle'
    aiSuggestions.value = []
    aiAdopted.value = []
    aiIgnored.value = []
    aiNotice.value = ''
    if (ui.aiDemoState !== 'success') applyDemo(ui.aiDemoState)
    submitNotice.value = null
    submitted.value = false
  },
  { immediate: true },
)

watch(
  () => [route.query.project, route.query.mode, route.query.request],
  () => {
    initializedKey.value = ''
    createdProjectId.value = ''
    void load()
  },
)

watch(
  () => auth.currentUser?.user_id ?? '',
  () => {
    aiToken += 1
    aiState.value = 'idle'
    aiNotice.value = ''
    initializedKey.value = ''
    createdProjectId.value = ''
    void load()
  },
)

const errorVariant = computed<StateVariant>(() => {
  const code = error.value?.code
  return code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN' ? 'forbidden' : 'error'
})

const errorNext = computed(() => {
  const code = error.value?.code
  if (code === 'NOT_FOUND') return '返回项目工作台，从左侧选择一个可填报的草稿项目。'
  if (code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN') {
    return '切换到项目成员或负责人账号后再试；系统管理员不介入借还业务。'
  }
  return '重试一次；若仍失败，请稍后再试或联系项目管理员。'
})

const showEmpty = computed(() => ui.mode === 'empty' || (empty.value && !pending.value))

const pageReady = computed(() => Boolean(error.value) || ready.value)

function retryAll(): void {
  ui.resetMode()
  void load()
}

const narrow = useNarrow()

onBeforeUnmount(() => {
  if (redirectTimer !== null) clearTimeout(redirectTimer)
})
</script>

<template>
  <div class="gf-page apply" :data-ready="pageReady ? 'true' : 'false'" data-screen="P7">


    <StatePanel v-if="skeleton" variant="loading" :rows="6" />

    <StatePanel
      v-else-if="error"
      :variant="errorVariant"
      :reason="error.message"
      :next="errorNext"
      @retry="retryAll"
    />

    <StatePanel
      v-else-if="showEmpty"
      variant="empty"
      title="没有可填报的草稿项目"
      reason="当前账号下没有可填报的草稿项目。"
      next="回到项目工作台新建立项，或选择已有的草稿项目。"
      :show-retry="false"
    />

    <div v-else-if="pending && !payload" class="apply__pending" />

    <section v-else-if="narrow" class="apply__guide">
      <span class="apply__guide-icon" aria-hidden="true">
        <AppIcon name="lock" :size="20" />
      </span>
      <h2 class="gf-display">请在电脑上完成填报</h2>
      <p class="apply__guide-text">
        批量勾选设备在手机上容易误选，请在电脑上完成填报。
      </p>
      <dl class="apply__guide-meta">
        <div>
          <dt>项目</dt>
          <dd>{{ target ? `${target.name}（${target.project_code}）` : '—' }}</dd>
        </div>
        <div>
          <dt>档期</dt>
          <dd class="gf-num">
            {{ formatDateRange(target?.planned_start ?? null, target?.planned_end ?? null) }}
          </dd>
        </div>
        <div>
          <dt>已选</dt>
          <dd><span class="gf-num">{{ selectedIds.length }}</span> 个实例</dd>
        </div>
        <div>
          <dt>提交条件</dt>
          <dd>{{ gatesOk ? '四项已满足' : `${failedGates} 项待处理` }}</dd>
        </div>
      </dl>
      <RouterLink to="/projects" class="gf-btn gf-btn--primary">返回项目工作台</RouterLink>
    </section>

    <form
      v-else-if="payload && (target || isNewProject)"
      class="apply__form-wrap"
      novalidate
      @submit.prevent="onSubmit"
      @keydown.enter="onEnter"
    >
      <header class="apply__bar">
        <div class="apply__bar-title">
          <RouterLink to="/projects" class="gf-btn gf-btn--quiet gf-btn--sm">
            <AppIcon name="chevron-right" :size="14" class="apply__back-icon" />
            项目工作台
          </RouterLink>
          <h1 class="gf-display apply__name">
            {{
              isNewProject
                ? '新建项目与设备填报'
                : isPendingEditMode
                  ? '修改待审批清单'
                  : isAppendMode
                    ? '追加借用申请'
                    : '立项与设备填报'
            }}
          </h1>
          <span v-if="target" class="gf-code-chip">{{ target.project_code }}</span>
          <span v-if="targetBatch" class="gf-code-chip">{{ targetBatch.request.request_id }}</span>
          <StatusBadge
            :tone="isPendingEditMode ? 'warning' : isAppendMode ? 'info' : 'neutral'"
            :label="
              isNewProject
                ? '新建草稿'
                : isPendingEditMode
                  ? `待审批 v${targetBatch?.request.version ?? 1}`
                  : isAppendMode
                    ? '追加'
                    : '草稿'
            "
            size="sm"
          />
        </div>
        <div class="apply__bar-actions">
          <RouterLink
            v-if="!isNewProject && !auth.isAdmin"
            :to="{ path: '/projects/new', query: { mode: 'new' } }"
            class="gf-btn gf-btn--quiet gf-btn--sm"
          >
            <AppIcon name="plus" :size="14" />
            新建空白项目
          </RouterLink>
          <button
            type="submit"
            class="gf-btn gf-btn--primary"
            :disabled="!canSubmit"
            :title="submitReason"
          >
            {{ submitLabel }}
          </button>
        </div>
      </header>

      <p v-if="readonlyReason" class="apply__notice is-warning" role="status">
        <AppIcon name="lock" :size="16" />
        <span>{{ readonlyReason }}</span>
      </p>

      <p
        v-if="submitNotice"
        class="apply__notice"
        :class="'is-' + submitNotice.tone"
        :role="submitNotice.tone === 'danger' ? 'alert' : 'status'"
      >
        <AppIcon :name="submitNotice.tone === 'success' ? 'check' : 'alert'" :size="16" />
        <span>
          <strong>{{ submitNotice.text }}</strong>
          <span v-if="submitNotice.next" class="apply__notice-next">{{ submitNotice.next }}</span>
        </span>
      </p>

      <div class="apply__columns">
        <div class="apply__col">
          <section class="panel" aria-labelledby="apply-base-title">
            <header class="panel__head">
              <h2 id="apply-base-title" class="gf-section-title">基本信息</h2>
            </header>
            <div class="apply__grid">
              <div class="gf-field apply__full">
                <label class="gf-label" for="apply-name">项目名</label>
                <input
                  id="apply-name"
                  v-model="form.name"
                  class="gf-input"
                  :class="{ 'is-invalid': showError('name') }"
                  type="text"
                  autocomplete="off"
                  :disabled="isMetaReadonly"
                  :aria-invalid="showError('name')"
                  :aria-describedby="showError('name') ? 'apply-name-error' : undefined"
                  @blur="touched.name = true"
                />
                <p v-if="showError('name')" id="apply-name-error" class="gf-invalid">
                  {{ errors.name }}
                </p>
              </div>

              <div class="gf-field apply__full">
                <span class="gf-label">借用档期</span>
                <DateRangeField
                  :start="form.start || null"
                  :end="form.end || null"
                  :min="today"
                  :disabled="isReadonly"
                  :invalid="showError('start') || showError('end')"
                  :describedby="showError('start') || showError('end') ? 'apply-date-error' : undefined"
                  @update:start="onDateStartUpdate"
                  @update:end="onDateEndUpdate"
                  @clear="onDateClear"
                />
                <p
                  v-if="showError('start') || showError('end')"
                  id="apply-date-error"
                  class="gf-invalid"
                >
                  {{ dateErrorText }}
                </p>
              </div>

              <div class="gf-field">
                <span class="gf-label">负责人</span>
                <p class="apply__readonly">{{ leadName }}</p>
              </div>

              <div class="gf-field apply__full">
                <span class="gf-label">小组成员</span>
                <MemberPicker
                  v-model="memberIds"
                  :options="accounts"
                  :exclude-id="target?.equipment_lead_id ?? auth.currentUser?.user_id ?? ''"
                  :disabled="isMetaReadonly"
                />
              </div>
            </div>
          </section>

          <section class="panel" aria-labelledby="apply-desc-title">
            <header class="panel__head">
              <h2 id="apply-desc-title" class="gf-section-title">拍摄描述</h2>
              <button type="button" class="gf-btn gf-btn--sm" :disabled="isReadonly" @click="aiOpen = true">
                AI 建议
                <span v-if="aiSuggestions.length" class="apply__ai-count gf-num">{{ aiSuggestions.length }}</span>
              </button>
            </header>
            <div class="apply__grid">
              <div class="gf-field">
                <label class="gf-label" for="apply-subject">题材</label>
                <input
                  id="apply-subject"
                  v-model="form.subject"
                  class="gf-input"
                  type="text"
                  placeholder="例如：毕业季人像"
                  :disabled="isReadonly"
                />
              </div>
              <div class="gf-field">
                <label class="gf-label" for="apply-scene">场景</label>
                <input
                  id="apply-scene"
                  v-model="form.scene"
                  class="gf-input"
                  type="text"
                  placeholder="例如：棚拍 + 校园外景"
                  :disabled="isReadonly"
                />
              </div>
              <div class="gf-field apply__full">
                <label class="gf-label" for="apply-description">详细描述</label>
                <textarea
                  id="apply-description"
                  v-model="form.description"
                  class="gf-textarea"
                  rows="4"
                  placeholder="机位、光线、需要补光的场景等"
                  :disabled="isMetaReadonly"
                />
              </div>
            </div>
          </section>
        </div>

        <section class="panel apply__devices" aria-labelledby="apply-devices-title">
          <header class="panel__head">
            <h2 id="apply-devices-title" class="gf-section-title">设备清单</h2>
            <p class="panel__count">
              <strong class="gf-num">{{ selectedCategoryCount }}</strong> 类 ·
              <span class="gf-num">{{ selectedIds.length }}</span> 个实例
            </p>
          </header>

          <div class="apply__toolbar">
            <label class="apply__search">
              <AppIcon name="search" :size="14" class="apply__search-icon" />
              <input
                v-model="searchQuery"
                type="search"
                class="gf-input apply__search-input"
                placeholder="搜索编号、型号或储位…"
                aria-label="搜索设备编号、型号或储位"
              />
            </label>

            <select v-model="selectedCategory" class="gf-select apply__cat-select" aria-label="按类别筛选">
              <option value="">全部类别（{{ searchMatchedAssets.length }}）</option>
              <option v-for="cat in categoryOptions" :key="cat.code" :value="cat.code">
                {{ cat.label }}（{{ cat.count }}）
              </option>
            </select>

            <div class="seg" role="group" aria-label="设备筛选">
              <button
                v-for="option in filterOptions"
                :key="option.value"
                type="button"
                class="seg__btn"
                :class="{ 'is-active': filter === option.value }"
                :aria-pressed="filter === option.value"
                @click="filter = option.value"
              >
                {{ option.label }}
                <span class="seg__count gf-num">{{ option.count }}</span>
              </button>
            </div>
          </div>

          <div
            ref="tableRegion"
            class="apply__table"
            role="region"
            tabindex="0"
            aria-label="设备实例清单"
          >
            <table class="gf-table devices">
              <colgroup>
                <col style="width: 48px" />
                <col style="width: 128px" />
                <col />
                <col style="width: 88px" />
                <col style="width: 96px" />
                <col style="width: 120px" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col"><span class="gf-visually-hidden">选择</span></th>
                  <th scope="col">资产编号</th>
                  <th scope="col">型号</th>
                  <th scope="col">类别</th>
                  <th scope="col">状态</th>
                  <th scope="col">档期检查</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="asset in visibleAssets"
                  :key="asset.instance_id"
                  :class="{
                    'is-selected': isSelected(asset),
                    'is-conflict': Boolean(conflictFor(asset)),
                  }"
                >
                  <td class="apply__pick">
                    <input
                      class="devices__check"
                      type="checkbox"
                      :checked="isSelected(asset)"
                      :disabled="isReadonly || (!isSelectable(asset) && !isSelected(asset))"
                      :aria-label="'选择 ' + asset.asset_code + '（' + asset.type_name + '）'"
                      :title="
                        isSelectable(asset)
                          ? ''
                          : asset.asset_code + ' 当前为' + PHYSICAL_STATUS_LABELS[asset.physical_status] + '，暂不可借用'
                      "
                      @change="toggle(asset)"
                    />
                  </td>
                  <td><span class="gf-code-chip">{{ asset.asset_code }}</span></td>
                  <td class="apply__model">{{ asset.type_name }}</td>
                  <td>{{ CATEGORY_LABELS[asset.category_code] }}</td>
                  <td>
                    <StatusBadge
                      :tone="PHYSICAL_STATUS_TONE[asset.physical_status]"
                      :label="PHYSICAL_STATUS_LABELS[asset.physical_status]"
                      size="sm"
                    />
                  </td>
                  <td>
                    <StatusBadge
                      v-if="conflictFor(asset)"
                      tone="danger"
                      label="档期冲突"
                      size="sm"
                      :title="conflictTitle(asset)"
                    />
                    <span v-else-if="isSelected(asset)" class="gf-muted">无重叠</span>
                    <span v-else class="gf-muted">—</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <p v-if="visibleAssets.length === 0" class="panel__empty">
            {{
              filter === 'selected'
                ? '还没有勾选设备：切回「全部」勾选具体实例。'
                : filter === 'unselected'
                  ? '全部设备都已勾选。'
                  : '当前没有可展示的设备实例。'
            }}
          </p>
          <p
            v-else-if="assets.length > 0 && assets.every((asset) => asset.physical_status !== 'available')"
            class="panel__empty"
          >
            当前档期无可用实例，试试改期或换型号。
          </p>

          <ul v-if="compatibilityHints.length > 0" class="apply__compat" aria-label="SPU 规格兼容性提示">
            <li
              v-for="hint in compatibilityHints"
              :key="hint.id"
              class="apply__compat-item"
              :class="'is-' + hint.tone"
            >
              <AppIcon name="alert" :size="14" />
              <span>{{ hint.text }}</span>
            </li>
          </ul>

          <ul class="apply__gates" aria-label="提交条件">
            <li
              v-for="item in gateItems"
              :key="item.key"
              class="apply__gate"
              :class="{ 'is-ok': item.ok }"
              :title="item.detail"
            >
              <AppIcon :name="item.ok ? 'check' : 'alert'" :size="14" />
              <span>{{ item.label }}</span>
            </li>
          </ul>
          <p v-if="failedGates > 0" class="apply__gate-detail" role="status">
            {{ gateItems.filter((item) => !item.ok).map((item) => `${item.label}：${item.detail}`).join('；') }}
          </p>
        </section>
      </div>

      <Drawer v-model="aiOpen" title="AI 建议" width="440px">
        <AiSuggestionPanel
          hide-head
          :state="aiState"
          :suggestions="aiSuggestions"
          :adopted-ids="aiAdopted"
          :ignored-ids="aiIgnored"
          :can-generate="aiCanGenerate"
          :disabled="isReadonly"
          :notice="aiNotice"
          :settings="aiSettings.settings"
          :config-open="aiSettingsOpen"
          @generate="runSuggest"
          @retry="retryAi"
          @cancel="cancelAi"
          @manual="manualSelect"
          @adopt="adoptSuggestion"
          @modify="modifySuggestion"
          @ignore="ignoreSuggestion"
          @settings-save="aiSettings.save"
          @update:config-open="aiSettingsOpen = $event"
        />
      </Drawer>
    </form>

    <div v-else class="apply__pending" />

    <ConfirmDialog
      v-model:open="submitOpen"
      :title="
        isPendingEditMode
          ? '确认保存待审清单修改'
          : isAppendMode
            ? '提交追加借用申请'
            : '提交立项申请'
      "
      :description="`${form.name || '未命名项目'} · ${dateLabel}`"
      :impact="
        isPendingEditMode
          ? `已选 ${selectedIds.length} 个实例（${selectedCategoryCount} 类）。保存后申请版本号递增，变动或新增明细的核查将重置为「未核查」。`
          : isAppendMode
            ? `已选 ${selectedIds.length} 个实例（${selectedCategoryCount} 类）。追加申请进入「待审批」，项目保持「活跃」，管理员批准后生成预约。`
            : `已选 ${selectedIds.length} 个实例（${selectedCategoryCount} 类），四项提交条件已满足。提交后申请与项目转为「待审批」，档期暂不占用；管理员批准后才写入有效预约。`
      "
      confirm-label="确认提交"
      cancel-label="返回修改"
      @confirm="confirmSubmit"
    />
  </div>
</template>

<style scoped>
.apply {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xl);
  min-width: 0;
}

.apply__back-icon {
  transform: rotate(180deg);
}

.panel {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.panel__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
}

.panel__head > div {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.panel__count {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  white-space: nowrap;
}

.panel__count strong {
  color: var(--gf-color-ink);
  font-weight: var(--gf-weight-semibold);
}

.panel__empty {
  padding: var(--gf-space-md);
  border: var(--gf-border-width) dashed var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-sm);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.apply__grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: var(--gf-space-md);
}

.apply__full {
  grid-column: 1 / -1;
}

.gf-input.is-invalid,
.gf-textarea.is-invalid {
  border-color: var(--gf-color-danger);
}

.seg {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  align-self: flex-start;
  padding: var(--gf-space-xs);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.seg__btn {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  min-height: var(--gf-control-height-sm);
  padding: var(--gf-space-xs) var(--gf-space-sm);
  border: 0;
  border-radius: var(--gf-radius-xs);
  background-color: transparent;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-medium);
  white-space: nowrap;
}

.seg__btn:hover {
  color: var(--gf-color-ink);
}

.seg__btn.is-active {
  background-color: var(--gf-color-surface);
  color: var(--gf-color-ink);
  box-shadow: var(--gf-shadow-card);
}

.seg__count {
  font-family: var(--gf-font-mono);
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.seg__btn.is-active .seg__count {
  color: var(--gf-color-primary-ink);
}

.devices caption {
  text-align: left;
}

.devices__check {
  width: var(--gf-icon-size);
  height: var(--gf-icon-size);
  accent-color: var(--gf-color-primary);
}

.devices tbody tr.is-selected td {
  background-color: var(--gf-color-primary-subtle);
}

.devices tbody tr.is-conflict td {
  background-color: var(--gf-color-danger-bg);
}

.apply__guide {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--gf-space-md);
  max-width: 640px;
  padding: var(--gf-space-xl);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.apply__guide-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--gf-control-height-touch);
  height: var(--gf-control-height-touch);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.apply__guide-text {
  color: var(--gf-color-ink-secondary);
}

.apply__guide-meta {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: var(--gf-space-sm) var(--gf-space-lg);
  width: 100%;
  margin: 0;
  padding: var(--gf-space-md) 0;
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.apply__guide-meta > div {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.apply__guide-meta dt {
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  color: var(--gf-color-ink-secondary);
}

.apply__guide-meta dd {
  margin: 0;
  overflow-wrap: anywhere;
}

.apply__pending {
  min-height: 220px;
}

@media (min-width: 1024px) and (max-width: 1279px) {
  .apply__grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 768px) {
  .apply {
    gap: var(--gf-space-lg);
  }

  .apply__guide {
    padding: var(--gf-space-lg);
  }

  .apply__grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .apply__guide-meta {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* ---------- P7 workbench: two columns, one screen, internal table scroll ---------- */

.apply__form-wrap {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  min-height: 0;
}

.apply__bar {
  position: sticky;
  top: 0;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  padding: var(--gf-space-sm) 0;
  background-color: var(--gf-color-canvas);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.apply__bar-title {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  min-width: 0;
}

.apply__name {
  white-space: nowrap;
}

.apply__bar-actions {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  flex: none;
}

.apply__ai-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  margin-left: 4px;
  padding: 0 5px;
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
  font-size: var(--gf-text-badge);
}

.apply__notice {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  font-size: var(--gf-text-micro);
}

.apply__notice.is-warning {
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.apply__notice.is-danger {
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.apply__notice.is-success {
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success-ink);
}

.apply__notice-next {
  display: block;
  margin-top: 2px;
}

.apply__columns {
  display: grid;
  grid-template-columns: minmax(340px, 400px) minmax(0, 1fr);
  gap: var(--gf-space-xl);
  align-items: start;
}

.apply__col {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  min-width: 0;
}

.apply__devices {
  min-width: 0;
}

.apply__toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.apply__search {
  position: relative;
  flex: 1 1 180px;
  min-width: 0;
}

.apply__search-icon {
  position: absolute;
  left: 10px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--gf-color-ink-muted);
  pointer-events: none;
}

.apply__search-input {
  padding-left: var(--gf-space-2xl);
}

.apply__cat-select {
  width: auto;
  min-width: 148px;
}

.apply__table {
  overflow-x: auto;
  overscroll-behavior: contain;
}

.apply__table .gf-table {
  min-width: 560px;
}

.apply__pick {
  text-align: center;
}

.apply__model {
  max-width: 220px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.apply__gates {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gf-space-sm);
  padding-top: var(--gf-space-md);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.apply__gate {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-medium);
}

.apply__gate.is-ok {
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success-ink);
}

.apply__gate-detail {
  font-size: var(--gf-text-micro);
  line-height: 1.45;
  color: var(--gf-color-warning-ink);
}

.apply__readonly {
  margin: 0;
  padding: var(--gf-space-xs) 0;
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-medium);
  color: var(--gf-color-ink);
}

.apply__compat {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  list-style: none;
  padding: 0;
  margin: 0;
}

.apply__compat-item {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-xs);
  padding: 6px 10px;
  border-radius: var(--gf-radius-sm);
  font-size: var(--gf-text-micro);
}

.apply__compat-item.is-warning {
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.apply__compat-item.is-danger {
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

@media (max-width: 1023px) {
  .apply__columns {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 768px) {
  .apply__bar {
    flex-wrap: wrap;
  }
}
</style>
