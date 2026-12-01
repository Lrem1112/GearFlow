<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import Drawer from '@/components/Drawer.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import DateRangeField from '@/components/forms/DateRangeField.vue'
import MemberPicker from '@/components/forms/MemberPicker.vue'
import AiSuggestionPanel from '@/components/projects/AiSuggestionPanel.vue'
import ConfirmDialog from '@/components/projects/ConfirmDialog.vue'
import {
  ApiError,
  getProject,
  listAccounts,
  listAssets,
  listProjects,
  submitProjectApplication,
  suggest,
  toApiError,
} from '@/api'
import { useResource } from '@/composables/useResource'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type {
  AssetView,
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
const route = useRoute()
const router = useRouter()

const mode = computed(() =>
  typeof route.query.mode === 'string' && route.query.mode ? route.query.mode : 'create',
)

async function fetchApply(): Promise<ApplyPayload> {
  const currentUser = auth.currentUser
  const projects = await listProjects({ role: 'all' })
  const requested = typeof route.query.project === 'string' ? route.query.project : ''

  let target: Project | null = null
  if (requested) {
    target = projects.find((project) => project.project_id === requested) ?? null
    if (!target) throw new ApiError('NOT_FOUND', `项目 ${requested} 不存在`)
  } else {
    target =
      projects.find(
        (project) =>
          project.equipment_lead_id === currentUser?.user_id &&
          project.project_status === 'draft',
      ) ?? null
  }

  if (!target) {
    return { target: null, detail: null, assets: [], details: [], accounts: [] }
  }

  const otherIds = projects
    .filter((project) => project.project_id !== target?.project_id)
    .map((project) => project.project_id)
  const othersPromise = Promise.allSettled(otherIds.map((id) => getProject(id)))

  const [detail, assets, accounts] = await Promise.all([
    getProject(target.project_id),
    listAssets(),
    listAccounts(),
  ])
  const otherResults = await othersPromise
  const details: ProjectDetail[] = [detail]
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
  emptyWhen: (value) => value.target === null,
})

const target = computed<Project | null>(() => payload.value?.target ?? null)
const assets = computed<AssetView[]>(() => payload.value?.assets ?? [])
const otherDetails = computed<ProjectDetail[]>(() => payload.value?.details ?? [])
const accounts = computed<User[]>(() => payload.value?.accounts ?? [])

const leadName = computed(() => {
  const leadId = target.value?.equipment_lead_id
  if (!leadId) return '—'
  return accounts.value.find((user) => user.user_id === leadId)?.display_name ?? leadId
})

const isLead = computed(() => target.value?.equipment_lead_id === auth.currentUser?.user_id)
const isDraftTarget = computed(() => target.value?.project_status === 'draft')
const isReadonly = computed(
  () => !isLead.value || mode.value !== 'create' || !isDraftTarget.value,
)

const readonlyReason = computed(() => {
  if (!isLead.value) {
    return '你不是本项目设备负责人：本页仅供查看，需要调整清单请联系负责人。'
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
/** Multi-select category chips; empty means every category. */
const categoryFilter = ref<string[]>([])

const categoryOptions = computed(() => {
  const counts = new Map<string, number>()
  for (const asset of assets.value) {
    counts.set(asset.category_code, (counts.get(asset.category_code) ?? 0) + 1)
  }
  return [...counts.entries()].map(([code, count]) => ({
    code,
    label: CATEGORY_LABELS[code as keyof typeof CATEGORY_LABELS] ?? code,
    count,
  }))
})

function inCategory(asset: AssetView): boolean {
  return categoryFilter.value.length === 0 || categoryFilter.value.includes(asset.category_code)
}

function toggleCategory(code: string): void {
  categoryFilter.value = categoryFilter.value.includes(code)
    ? categoryFilter.value.filter((item) => item !== code)
    : [...categoryFilter.value, code]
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

const filterOptions = computed(() => [
  { value: 'all' as const, label: '全部', count: assets.value.filter(inCategory).length },
  { value: 'selected' as const, label: '仅看已选', count: selectedIds.value.length },
  {
    value: 'unselected' as const,
    label: '未选设备',
    count: assets.value.filter(inCategory).length - selectedIds.value.length,
  },
])

const visibleAssets = computed(() => {
  const base = assets.value.filter(inCategory)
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

const conflictHits = computed<ConflictHit[]>(() => {
  if (!datesValid.value || selectedIds.value.length === 0) return []
  const selected = new Set(selectedIds.value)
  const codeOf = new Map(assets.value.map((asset) => [asset.instance_id, asset.asset_code]))
  const raw: RawConflict[] = []

  for (const projectDetail of otherDetails.value) {
    for (const batch of projectDetail.batches) {
      if (['draft', 'cancelled', 'rejected'].includes(batch.request.request_status)) continue
      for (const line of batch.lines) {
        if (!selected.has(line.instance_id)) continue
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

const composing = ref(false)

function onCompositionStart(): void {
  composing.value = true
}

function onCompositionEnd(): void {
  composing.value = false
}

function onEnter(event: KeyboardEvent): void {
  if (event.isComposing || composing.value || event.keyCode === 229) {
    event.preventDefault()
  }
}

const submitOpen = ref(false)
const submitted = ref(false)
const submittedRequestId = ref('')
const submitting = ref(false)
const submitNotice = ref<Notice | null>(null)

watch(
  () => [form.name, form.start, form.end],
  () => {
    if (submitNotice.value?.tone === 'danger') submitNotice.value = null
  },
)

const canSubmit = computed(
  () =>
    Boolean(
      isLead.value &&
        mode.value === 'create' &&
        isDraftTarget.value &&
        formValid.value &&
        gatesOk.value &&
        !submitted.value &&
        !submitting.value,
    ),
)

const submitLabel = computed(() => {
  if (submitting.value) return '提交中…'
  if (submitted.value) return '已提交，等待审批'
  return '提交审批'
})

const submitReason = computed(() => {
  if (!isLead.value) return '你不是本项目负责人：提交已关闭，可在项目工作台查看进度。'
  if (mode.value !== 'create') return '当前为查看状态，提交已关闭。'
  if (!isDraftTarget.value) {
    return `项目当前为「${
      target.value ? PROJECT_STATUS_LABELS[target.value.project_status] : '—'
    }」，只有草稿项目可以提交；可在项目工作台跟踪进度。`
  }
  if (submitting.value) return '正在提交并校验全量档期冲突，请稍候…'
  if (submitted.value) {
    return `${submittedRequestId.value || '本申请'} 已提交，项目转为「待审批」；管理员批准前不生成有效预约。`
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
  if (submitting.value || !target.value) return
  submitOpen.value = false
  submitting.value = true
  submitNotice.value = null
  const projectId = target.value.project_id
  try {
    const result = await submitProjectApplication({
      project_id: projectId,
      request_id: submittedRequestId.value || undefined,
      name: form.name,
      planned_start: form.start,
      planned_end: form.end,
      description: form.description,
      instance_ids: [...selectedIds.value],
      member_ids: [...memberIds.value],
      application_note: applicationNote(),
    })
    submitted.value = true
    submittedRequestId.value = result.request_id
    submitNotice.value = {
      tone: 'success',
      text: `已提交 ${result.request_id}，项目转为「待审批」。`,
      next: '管理员批准前不生成有效预约；正在返回项目工作台查看状态…',
    }
    window.setTimeout(() => {
      void router.push({ path: '/projects', query: { id: projectId } })
    }, 900)
  } catch (caught) {
    const apiError = toApiError(caught)
    submitNotice.value = {
      tone: 'danger',
      text: apiError.message,
      next: submitNext(apiError.code),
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
    const result = await suggest(aiInput.value)
    if (token !== aiToken) return
    aiSuggestions.value = result
    aiState.value = result.length > 0 ? 'success' : 'empty'
  } catch (caught) {
    if (token !== aiToken) return
    const apiError = toApiError(caught)
    aiNotice.value = apiError.message
    aiState.value = 'error'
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
  if (suggestion.category_code === 'BAT' || suggestion.category_code === 'DAT') {
    aiNotice.value = '配件仅作防漏提示：请在右侧清单手动勾选电池 / 存储卡。'
    return
  }
  const candidates = assets.value
    .filter(
      (asset) =>
        asset.type_id === suggestion.type_id &&
        asset.physical_status === 'available' &&
        !isSelected(asset),
    )
    .slice(0, Math.max(1, suggestion.quantity))
  if (candidates.length === 0) {
    aiNotice.value = `没有可用的 ${suggestion.type_name} 实例；请更换型号或调整档期。`
    return
  }
  selectedIds.value = [...selectedIds.value, ...candidates.map((asset) => asset.instance_id)]
  aiAdopted.value = [...aiAdopted.value, suggestion.suggestion_id]
  aiNotice.value = `已采纳 ${candidates.length} 个 ${suggestion.type_name} 实例${
    candidates.length < suggestion.quantity
      ? `（建议 ${suggestion.quantity} 个，可用不足）`
      : ''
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
  () => `${auth.currentUser?.user_id ?? ''}:${payload.value?.target?.project_id ?? ''}`,
  () => {
    const current = payload.value
    const userId = auth.currentUser?.user_id ?? ''
    if (!current?.target) {
      initializedKey.value = ''
      return
    }
    const key = `${userId}:${current.target.project_id}`
    if (initializedKey.value === key) return
    initializedKey.value = key
    form.name = current.target.name
    form.start = current.target.planned_start
    form.end = current.target.planned_end
    form.subject = ''
    form.scene = ''
    form.description = current.target.description
    memberIds.value = (current.detail?.members ?? [])
      .filter((member) => member.member_role === 'participant')
      .map((member) => member.user_id)
    const draftLines =
      current.detail?.batches.find((batch) => batch.request.request_status === 'draft')
        ?.lines ?? []
    const validIds = new Set(current.assets.map((asset) => asset.instance_id))
    selectedIds.value = draftLines
      .map((line) => line.instance_id)
      .filter((id) => validIds.has(id))
    filter.value = 'all'
    aiState.value = 'idle'
    aiSuggestions.value = []
    aiAdopted.value = []
    aiIgnored.value = []
    aiNotice.value = ''
    // 进入页面时若开发开关已停在某个非成功态，AI 卡片直接对齐该状态。
    if (ui.aiDemoState !== 'success') applyDemo(ui.aiDemoState)
    submitNotice.value = null
    submitted.value = false
  },
  { immediate: true },
)

watch(
  () => route.query.project,
  () => {
    void load()
  },
)

watch(
  () => auth.currentUser?.user_id ?? '',
  () => {
    aiToken += 1
    aiState.value = 'idle'
    aiNotice.value = ''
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

const narrow = ref(false)
let media: MediaQueryList | null = null

function syncNarrow(event: MediaQueryList | MediaQueryListEvent): void {
  narrow.value = event.matches
}

onMounted(() => {
  media = window.matchMedia('(max-width: 768px)')
  narrow.value = media.matches
  media.addEventListener('change', syncNarrow)
})

onBeforeUnmount(() => {
  media?.removeEventListener('change', syncNarrow)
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
      v-else-if="payload && target"
      class="apply__form-wrap"
      novalidate
      @submit.prevent="onSubmit"
      @compositionstart="onCompositionStart"
      @compositionend="onCompositionEnd"
      @keydown.enter="onEnter"
    >
      <header class="apply__bar">
        <div class="apply__bar-title">
          <RouterLink to="/projects" class="gf-btn gf-btn--quiet gf-btn--sm">
            <AppIcon name="chevron-right" :size="14" class="apply__back-icon" />
            项目工作台
          </RouterLink>
          <h1 class="gf-display apply__name">立项与设备填报</h1>
          <span class="gf-code-chip">{{ target.project_code }}</span>
          <StatusBadge tone="neutral" label="草稿" size="sm" />
        </div>
        <div class="apply__bar-actions">
          <button type="button" class="gf-btn" :disabled="isReadonly" @click="aiOpen = true">
            AI 建议
            <span v-if="aiSuggestions.length" class="apply__ai-count gf-num">{{ aiSuggestions.length }}</span>
          </button>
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
                  :disabled="isReadonly"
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
                  @update:start="form.start = $event ?? ''"
                  @update:end="form.end = $event ?? ''"
                />
                <p
                  v-if="showError('start') || showError('end')"
                  id="apply-date-error"
                  class="gf-invalid"
                >
                  {{ errors.start || errors.end }}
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
                  :exclude-id="target.equipment_lead_id"
                  :disabled="isReadonly"
                />
              </div>
            </div>
          </section>

          <section class="panel" aria-labelledby="apply-desc-title">
            <header class="panel__head">
              <h2 id="apply-desc-title" class="gf-section-title">拍摄描述</h2>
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
                  :disabled="isReadonly"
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

          <div class="apply__cats" role="group" aria-label="按类别筛选">
            <button
              type="button"
              class="apply__cat"
              :class="{ 'is-active': categoryFilter.length === 0 }"
              :aria-pressed="categoryFilter.length === 0"
              @click="categoryFilter = []"
            >
              全部类别
            </button>
            <button
              v-for="cat in categoryOptions"
              :key="cat.code"
              type="button"
              class="apply__cat"
              :class="{ 'is-active': categoryFilter.includes(cat.code) }"
              :aria-pressed="categoryFilter.includes(cat.code)"
              @click="toggleCategory(cat.code)"
            >
              {{ cat.label }}
              <span class="gf-num">{{ cat.count }}</span>
            </button>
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
          @generate="runSuggest"
          @retry="retryAi"
          @cancel="cancelAi"
          @manual="manualSelect"
          @adopt="adoptSuggestion"
          @modify="modifySuggestion"
          @ignore="ignoreSuggestion"
        />
      </Drawer>
    </form>

    <div v-else class="apply__pending" />

    <ConfirmDialog
      v-model:open="submitOpen"
      title="提交立项申请"
      :description="`${form.name || '未命名项目'} · ${dateLabel}`"
      :impact="`已选 ${selectedIds.length} 个实例（${selectedCategoryCount} 类），四项提交条件已满足。提交后申请与项目转为「待审批」，档期暂不占用；管理员批准后才写入有效预约。`"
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

.apply__head {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.apply__title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.apply__back-icon {
  transform: rotate(180deg);
}

.apply__lede {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 var(--gf-space-md);
  color: var(--gf-color-ink-secondary);
}

/* "负责人 吴成员" is one label-value block: it moves to the next line whole
   instead of splitting the name ("吴成" / "员"). */
.apply__lede-nowrap {
  white-space: nowrap;
}

.apply__date-hint {
  margin-top: var(--gf-space-sm);
}

.apply__banner {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  font-size: var(--gf-text-micro);
}

.apply__banner.is-warning {
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.apply__body {
  display: grid;
  grid-template-columns: minmax(360px, 440px) minmax(0, 1fr);
  gap: var(--gf-space-xl);
  align-items: start;
}

.apply__left,
.apply__right {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  min-width: 0;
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

.devices__conflict {
  display: block;
  margin-top: var(--gf-space-xs);
  font-size: var(--gf-text-badge);
  color: var(--gf-color-danger);
  overflow-wrap: anywhere;
}

.submit {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
  margin-top: var(--gf-space-md);
  padding-top: var(--gf-space-md);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.submit__reason {
  max-width: 56ch;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.submit__notice {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  margin-top: var(--gf-space-md);
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success-ink);
}

.submit__notice.is-danger {
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.submit__notice-body {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.submit__notice-next {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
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

@media (max-width: 1279px) {
  .apply__body {
    grid-template-columns: minmax(320px, 380px) minmax(0, 1fr);
  }
}

@media (min-width: 1024px) and (max-width: 1279px) {
  .apply__grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 1023px) {
  .apply__body {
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
  align-items: stretch;
  min-height: 0;
}

.apply__col {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  min-width: 0;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
}

.apply__devices {
  min-height: 0;
}

.apply__table {
  flex: 1 1 auto;
  min-height: 0;
  overflow: auto;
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

.apply__cats {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gf-space-xs);
}

.apply__cat {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 28px;
  padding: 0 10px;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-surface);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.apply__cat:hover {
  border-color: var(--gf-color-hairline-strong);
  color: var(--gf-color-ink);
}

.apply__cat.is-active {
  border-color: var(--gf-color-primary);
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
}

.apply__cat .gf-num {
  color: var(--gf-color-ink-muted);
  font-size: var(--gf-text-badge);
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

.apply__readonly {
  display: flex;
  align-items: center;
  min-height: var(--gf-control-height);
  padding: 0 10px;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
}

@media (min-width: 1024px) {
  .apply {
    height: calc(100dvh - var(--gf-shell-topbar, 64px));
    padding-bottom: var(--gf-space-sm);
    overflow: hidden;
  }

  .apply__form-wrap {
    flex: 1 1 auto;
  }

  .apply__columns {
    flex: 1 1 auto;
  }
}

@media (max-width: 1023px) {
  .apply__columns {
    grid-template-columns: minmax(0, 1fr);
  }

  .apply__col {
    overflow: visible;
  }

  .apply__table {
    max-height: 420px;
  }
}

@media (max-width: 768px) {
  .apply__bar {
    flex-wrap: wrap;
  }
}
</style>
