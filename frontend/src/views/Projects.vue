<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import Drawer from '@/components/Drawer.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import EvidenceUploader from '@/components/operations/EvidenceUploader.vue'
import { useNarrow } from '@/components/operations/useNarrow'
import ActionDialog from '@/components/review/ActionDialog.vue'
import ConfirmDialog from '@/components/projects/ConfirmDialog.vue'
import HandoverTab from '@/components/projects/HandoverTab.vue'
import LinesTab from '@/components/projects/LinesTab.vue'
import OverviewTab from '@/components/projects/OverviewTab.vue'
import ProjectListItem from '@/components/projects/ProjectListItem.vue'
import ProjectTabs from '@/components/projects/ProjectTabs.vue'
import RequestsTab from '@/components/projects/RequestsTab.vue'
import TimelineTab from '@/components/projects/TimelineTab.vue'
import {
  cancelLine,
  confirmLoss,
  declareReturn,
  getAsset,
  getProject,
  listAccounts,
  listInbox,
  listProjects,
  markProjectCompleted,
  reopenRequestAsDraft,
  toApiError,
} from '@/api'
import { useResource } from '@/composables/useResource'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type {
  AssetDetail,
  Batch,
  BorrowLineView,
  BorrowRequest,
  DamageRecord,
  Evidence,
  InboxItem,
  InspectionRecord,
  Project,
  ProjectDetail,
  User,
} from '@/types/entities'
import type { Tone } from '@/types/labels'
import {
  DAMAGE_SEVERITY_LABELS,
  DAMAGE_SEVERITY_TONE,
  HANDOVER_KIND_LABELS,
  INBOX_KIND_LABELS,
  INBOX_KIND_TONE,
  INSPECTION_RESULT_LABELS,
  INSPECTION_RESULT_TONE,
  LINE_STATUS_LABELS,
  LINE_STATUS_TONE,
  PROJECT_STATUS_LABELS,
  PROJECT_STATUS_TONE,
  REQUEST_STATUS_LABELS,
  REVIEW_RESULT_LABELS,
  REVIEW_RESULT_TONE,
  REQUEST_STATUS_TONE,
  REQUEST_TYPE_LABELS,
} from '@/types/labels'
import type { StateVariant } from '@/types/ui'
import { errorReason, isConflictError } from '@/utils/errorCopy'
import { formatDateRange, formatDateTime } from '@/utils/format'
import ConfirmDrawer from '@/views/ConfirmDrawer.vue'
import { assetSrc } from '@/components/operations/evidence'

interface ListPayload {
  lead: Project[]
  participant: Project[]
  archived: Project[]
  inbox: InboxItem[]
  details: Record<string, ProjectDetail>
  accounts: User[]
}

interface DetailPayload {
  detail: ProjectDetail
  accounts: User[]
  assets: AssetDetail[]
}

interface HandoverRow {
  id: string
  kind: string
  occurredAt: string
  operator: string
  evidence: string
  result: string
  resultTone: Tone
  damage: string
  damageTone: Tone
  assetCode: string
}

interface HandoverDetail {
  row: HandoverRow
  lineId: string
  location: string
  evidenceId: string | null
  evidenceRef: string | null
  inspection: (InspectionRecord & { damage: DamageRecord | null }) | null
  note: string
}

interface TimelineEvent {
  id: string
  at: string
  action: string
  actor: string
  target: string
  result: string
  tone: Tone
}

type PendingAction =
  | { kind: 'complete' }
  | { kind: 'cancel'; line: BorrowLineView }

interface Notice {
  tone: 'success' | 'danger'
  text: string
  next?: string
}

const TERMINAL_LINE_STATUSES: ReadonlyArray<BorrowLineView['line_status']> = [
  'inspected',
  'cancelled',
  'closed_lost',
  'rejected',
]

const auth = useAuthStore()
const ui = useUiStore()
const route = useRoute()
const router = useRouter()

const me = computed(() => auth.currentUser)
const isManager = computed(() => auth.role === 'equipment_manager')
const selectedId = computed(() => (typeof route.query.id === 'string' ? route.query.id : ''))
const hasConfirm = computed(
  () => typeof route.query.confirm === 'string' && route.query.confirm.length > 0,
)

async function fetchList(): Promise<ListPayload> {
  const [lead, participant, all, inbox, accounts] = await Promise.all([
    listProjects({ role: 'lead', include_archived: true }),
    listProjects({ role: 'participant', include_archived: true }),
    isManager.value
      ? listProjects({ role: 'all', include_archived: true })
      : Promise.resolve<Project[]>([]),
    listInbox(),
    listAccounts(),
  ])

  const archivedMap = new Map<string, Project>()
  for (const project of [...lead, ...participant, ...all]) {
    if (project.project_status === 'archived') archivedMap.set(project.project_id, project)
  }
  const leadActive = lead.filter((project) => project.project_status !== 'archived')
  const participantActive = participant.filter(
    (project) => project.project_status !== 'archived',
  )
  const archived = [...archivedMap.values()].sort((a, b) =>
    a.project_code.localeCompare(b.project_code),
  )

  const ids = [
    ...new Set(
      [...leadActive, ...participantActive, ...archived].map((project) => project.project_id),
    ),
  ]
  const results = await Promise.allSettled(ids.map((id) => getProject(id)))
  const details: Record<string, ProjectDetail> = {}
  for (const result of results) {
    if (result.status === 'fulfilled') {
      details[result.value.project.project_id] = result.value
    }
  }

  return {
    lead: leadActive,
    participant: participantActive,
    archived,
    inbox,
    details,
    accounts,
  }
}

async function fetchDetail(projectId: string): Promise<DetailPayload> {
  const [detail, accounts] = await Promise.all([getProject(projectId), listAccounts()])
  const codes = [
    ...new Set(
      detail.batches.flatMap((batch) => batch.lines.map((line) => line.asset.asset_code)),
    ),
  ]
  const assets = await Promise.all(codes.map((code) => getAsset(code)))
  return { detail, accounts, assets }
}

const {
  data: listData,
  error: listError,
  skeleton: listSkeleton,
  empty: listEmpty,
  load: loadList,
  ready: listReady,
} = useResource(fetchList, {
  emptyWhen: (value) =>
    value.lead.length === 0 && value.participant.length === 0 && value.archived.length === 0,
})

const {
  data: detailData,
  error: detailError,
  pending: detailPending,
  skeleton: detailSkeleton,
  load: loadDetail,
  ready: detailReady,
} = useResource<DetailPayload | null>(
  async () => (selectedId.value ? fetchDetail(selectedId.value) : null),
  { immediate: false },
)

watch(
  selectedId,
  (id) => {
    if (id) void loadDetail()
  },
  { immediate: true },
)

watch(hasConfirm, (now, before) => {
  if (before && !now) void refresh()
})

watch(
  () => route.query.confirm,
  (now, before) => {
    if (now && before && now !== before) void loadDetail()
  },
)

const detailPayload = computed<DetailPayload | null>(() => {
  const payload = detailData.value
  if (!payload) return null
  if (payload.detail.project.project_id !== selectedId.value) return null
  return payload
})

const detail = computed<ProjectDetail | null>(() => detailPayload.value?.detail ?? null)
const project = computed<Project | null>(() => detail.value?.project ?? null)

const leadProjects = computed(() => listData.value?.lead ?? [])
const participantProjects = computed(() => listData.value?.participant ?? [])
const archivedProjects = computed(() => listData.value?.archived ?? [])
const inboxItems = computed(() => listData.value?.inbox ?? [])
const detailsMap = computed(() => listData.value?.details ?? {})

function requestOf(projectId: string): BorrowRequest | null {
  return detailsMap.value[projectId]?.batches[0]?.request ?? null
}

function roleLabelFor(item: Project): string {
  if (item.equipment_lead_id === me.value?.user_id) return '负责人'
  const members = detailsMap.value[item.project_id]?.members ?? []
  if (members.some((member) => member.user_id === me.value?.user_id)) return '参与者'
  return '管理员'
}

function nameOf(userId: string | null): string {
  if (!userId) return '—'
  const accounts = detailPayload.value?.accounts ?? listData.value?.accounts ?? []
  return accounts.find((user) => user.user_id === userId)?.display_name ?? userId
}

const projectLines = computed<BorrowLineView[]>(
  () => detail.value?.batches.flatMap((batch) => batch.lines) ?? [],
)
const currentBatch = computed<Batch | null>(() => detail.value?.batches[0] ?? null)
const currentRequest = computed<BorrowRequest | null>(() => currentBatch.value?.request ?? null)

const isMember = computed(
  () => detail.value?.members.some((member) => member.user_id === me.value?.user_id) ?? false,
)
const isLead = computed(
  () => detail.value?.project.equipment_lead_id === me.value?.user_id,
)
const managerNonMember = computed(
  () => isManager.value && !isMember.value && !isLead.value,
)

const myRoleLabel = computed(() => {
  if (!detail.value) return '—'
  if (isLead.value) return '设备负责人'
  if (isMember.value) return '普通参与者'
  if (isManager.value) return '非成员管理员'
  return '只读'
})

const leadName = computed(() => {
  if (!detail.value) return '—'
  const leadId = detail.value.project.equipment_lead_id
  return (
    detail.value.members.find((member) => member.user_id === leadId)?.display_name ??
    nameOf(leadId)
  )
})

const openLines = computed(() =>
  projectLines.value.filter((line) => !TERMINAL_LINE_STATUSES.includes(line.line_status)),
)


const canComplete = computed(
  () =>
    isLead.value &&
    project.value?.project_status === 'active' &&
    openLines.value.length === 0,
)

const completeReason = computed(() => {
  if (!isLead.value) return '仅项目设备负责人可以标记拍摄完毕。'
  if (project.value?.project_status !== 'active') {
    return `项目当前为「${
      project.value ? PROJECT_STATUS_LABELS[project.value.project_status] : '—'
    }」，不能标记拍摄完毕。`
  }
  if (openLines.value.length > 0) {
    return `还有 ${openLines.value.length} 件设备未归还或未验收。`
  }
  return '全部设备已终结，可以标记拍摄完毕。'
})

const editReason = computed(() => {
  if (pendingBatch.value) {
    return '待审批期间可点「修改清单」调整：修改后版本号 +1，改动行核查重置为未核查。'
  }
  if (rejectedRequest.value) {
    return '已有驳回批次，原申请记录保留；可点「修改后重提」保持原编号重开修改。'
  }
  return '该状态下不提供清单编辑入口。'
})

const canAct = computed(
  () => Boolean(isLead.value && project.value && project.value.project_status !== 'archived'),
)

const batchProgress = computed(() => {
  const batch = currentBatch.value
  if (!batch) return '—'
  return `${batch.request.request_id} · 本批 ${batch.review_done}/${batch.review_total} 已核查 · 项目累计 ${projectLines.value.length} 件`
})

const VALID_TABS = new Set(['overview', 'requests', 'lines', 'handover', 'timeline'])
const activeTab = ref(
  typeof route.query.tab === 'string' && VALID_TABS.has(route.query.tab) ? route.query.tab : 'overview',
)
watch(
  () => route.query.tab,
  (tab) => {
    if (typeof tab === 'string' && VALID_TABS.has(tab)) {
      activeTab.value = tab
    }
  },
)
const tabs = computed(() => [
  { id: 'overview', label: '概览' },
  { id: 'requests', label: '申请', count: detail.value?.batches.length },
  { id: 'lines', label: '设备明细', count: projectLines.value.length },
  { id: 'handover', label: '交接与验收' },
  { id: 'timeline', label: '时间线' },
])

const editReasonId = useId()

const handoverDetails = computed<HandoverDetail[]>(() => {
  const payload = detailPayload.value
  if (!payload) return []
  const lineIds = new Set(projectLines.value.map((line) => line.line_id))
  const lineCode = new Map(
    projectLines.value.map((line) => [line.line_id, line.asset.asset_code]),
  )
  const evidenceById = new Map<string, Evidence>()
  const inspectionByLine = new Map<
    string,
    InspectionRecord & { damage: DamageRecord | null }
  >()

  for (const asset of payload.assets) {
    for (const evidence of asset.evidence) evidenceById.set(evidence.evidence_id, evidence)
    for (const inspection of asset.inspections) {
      if (lineIds.has(inspection.line_id) && inspection.is_current) {
        inspectionByLine.set(inspection.line_id, inspection)
      }
    }
  }

  const rows: HandoverDetail[] = []
  for (const asset of payload.assets) {
    for (const record of asset.handovers) {
      if (!lineIds.has(record.line_id)) continue
      const inspection = inspectionByLine.get(record.line_id) ?? null
      const evidence = record.evidence_id
        ? evidenceById.get(record.evidence_id) ?? null
        : null
      const evidenceText = evidence
        ? '已留证照片'
        : record.location_description
          ? `位置 · ${record.location_description}`
          : '—'
      rows.push({
        row: {
          id: record.record_id,
          kind: HANDOVER_KIND_LABELS[record.kind],
          occurredAt: record.occurred_at,
          operator: record.operator_name,
          evidence: evidenceText,
          result: inspection ? INSPECTION_RESULT_LABELS[inspection.result] : '—',
          resultTone: inspection ? INSPECTION_RESULT_TONE[inspection.result] : 'neutral',
          damage: inspection?.damage
            ? DAMAGE_SEVERITY_LABELS[inspection.damage.severity]
            : '—',
          damageTone: inspection?.damage
            ? DAMAGE_SEVERITY_TONE[inspection.damage.severity]
            : 'neutral',
          assetCode: lineCode.get(record.line_id) ?? '—',
        },
        lineId: record.line_id,
        location: record.location_description ?? '—',
        evidenceId: evidence?.evidence_id ?? record.evidence_id ?? null,
        evidenceRef: evidence?.object_reference ?? null,
        inspection,
        note: inspection?.note ?? '',
      })
    }
  }
  return rows.sort((a, b) => b.row.occurredAt.localeCompare(a.row.occurredAt))
})

const handoverRows = computed(() => handoverDetails.value.map((entry) => entry.row))

const timelineEvents = computed<TimelineEvent[]>(() => {
  const payload = detailPayload.value
  if (!payload || !detail.value) return []
  const current = detail.value
  const lineIds = new Set(projectLines.value.map((line) => line.line_id))
  const lineCode = new Map(
    projectLines.value.map((line) => [line.line_id, line.asset.asset_code]),
  )
  const events: TimelineEvent[] = []

  events.push({
    id: `project-created-${current.project.project_id}`,
    at: current.project.created_at,
    action: '创建项目',
    actor: nameOf(current.project.creator_id),
    target: current.project.project_code,
    result: '项目创建',
    tone: 'neutral',
  })

  for (const batch of current.batches) {
    const request = batch.request
    if (request.submitted_at) {
      events.push({
        id: `submit-${request.request_id}`,
        at: request.submitted_at,
        action: '提交申请',
        actor: nameOf(request.submitted_by),
        target: request.request_id,
        result: `${REQUEST_TYPE_LABELS[request.request_type]} · ${REQUEST_STATUS_LABELS[request.request_status]}`,
        tone: REQUEST_STATUS_TONE[request.request_status],
      })
    }
    if (request.decided_at) {
      if (request.request_status === 'rejected') {
        events.push({
          id: `reject-${request.request_id}`,
          at: request.decided_at,
          action: '驳回申请',
          actor: nameOf(request.approved_by),
          target: request.request_id,
          result: request.reject_reason
            ? `已驳回：${request.reject_reason}`
            : '已驳回',
          tone: 'danger',
        })
      } else if (request.request_status === 'cancelled') {
        events.push({
          id: `cancel-${request.request_id}`,
          at: request.decided_at,
          action: '取消申请',
          actor: '—',
          target: request.request_id,
          result: '已取消',
          tone: 'neutral',
        })
      } else {
        events.push({
          id: `approve-${request.request_id}`,
          at: request.decided_at,
          action: '批准申请',
          actor: nameOf(request.approved_by),
          target: request.request_id,
          result: `已批准 · v${request.version}`,
          tone: 'success',
        })
      }
    }
  }

  const seenReturns = new Set<string>()
  for (const line of projectLines.value) {
    const declaration = line.return_declaration
    if (!declaration || seenReturns.has(declaration.return_id)) continue
    seenReturns.add(declaration.return_id)
    const linesOfReturn = projectLines.value.filter(
      (item) => item.return_id === declaration.return_id,
    )
    const received = linesOfReturn.every((item) => item.line_status !== 'checked_out')
    events.push({
      id: `return-${declaration.return_id}`,
      at: declaration.submitted_at,
      action: declaration.is_early ? '提前归还申报' : '归还申报',
      actor: nameOf(declaration.submitted_by),
      target: `${declaration.line_ids.length} 件设备`,
      result: received ? '库房已签收' : '等待库房签收',
      tone: received ? 'success' : 'warning',
    })
  }

  for (const asset of payload.assets) {
    for (const record of asset.handovers) {
      if (!lineIds.has(record.line_id)) continue
      events.push({
        id: `handover-${record.record_id}`,
        at: record.occurred_at,
        action: record.kind === 'checkout' ? '确认出库' : '确认收到',
        actor: record.operator_name,
        target: lineCode.get(record.line_id) ?? '—',
        result: record.kind === 'checkout' ? '已出库' : '已接收',
        tone: record.kind === 'checkout' ? 'info' : 'success',
      })
    }
    for (const inspection of asset.inspections) {
      if (!lineIds.has(inspection.line_id)) continue
      if (inspection.version > 1) {
        events.push({
          id: `inspection-${inspection.inspection_id}`,
          at: inspection.amended_at ?? inspection.inspected_at,
          action: '验收资料修订',
          actor: inspection.amended_by ? nameOf(inspection.amended_by) : inspection.inspector_name,
          target: lineCode.get(inspection.line_id) ?? '—',
          result: inspection.amend_reason ?? `v${inspection.version} 追加修订`,
          tone: 'info',
        })
      } else {
        events.push({
          id: `inspection-${inspection.inspection_id}`,
          at: inspection.inspected_at,
          action: '提交验收',
          actor: inspection.inspector_name,
          target: lineCode.get(inspection.line_id) ?? '—',
          result:
            inspection.result === 'intact'
              ? '完好，释放占用'
              : `异常 · ${
                  inspection.damage
                    ? DAMAGE_SEVERITY_LABELS[inspection.damage.severity]
                    : '未定级'
                }`,
          tone: inspection.result === 'intact' ? 'success' : 'danger',
        })
      }
    }
    if (asset.loss_closure && lineIds.has(asset.loss_closure.line_id)) {
      events.push({
        id: `loss-${asset.loss_closure.closure_id}`,
        at: asset.loss_closure.confirmed_at ?? '',
        action: '遗失登记',
        actor: nameOf(asset.loss_closure.admin_id),
        target: lineCode.get(asset.loss_closure.line_id) ?? '—',
        result:
          asset.loss_closure.status === 'confirmed'
            ? '已关闭（双方确认）'
            : asset.loss_closure.status === 'rejected'
              ? '负责人拒绝，回到已出库'
              : '等待负责人确认',
        tone: asset.loss_closure.status === 'confirmed' ? 'neutral' : 'warning',
      })
    }
  }

  return events.sort((a, b) => b.at.localeCompare(a.at))
})

const requestDrawer = ref<Batch | null>(null)
const requestDrawerOpen = computed({
  get: () => requestDrawer.value !== null,
  set: (value: boolean) => {
    if (!value) requestDrawer.value = null
  },
})

const handoverDrawer = ref<HandoverDetail | null>(null)
const handoverDrawerOpen = computed({
  get: () => handoverDrawer.value !== null,
  set: (value: boolean) => {
    if (!value) handoverDrawer.value = null
  },
})

const lossItem = ref<InboxItem | null>(null)
const lossBusy = ref(false)

function clearLossQuery(): void {
  if (typeof route.query.loss !== 'string') return
  const query: Record<string, string> = {}
  for (const [key, value] of Object.entries(route.query)) {
    if (key !== 'loss' && typeof value === 'string') query[key] = value
  }
  void router.replace({ path: '/projects', query })
}

watch(
  () => [route.query.loss, inboxItems.value] as const,
  ([lossKey, items]) => {
    if (typeof lossKey !== 'string' || !lossKey) return
    const match = items.find(
      (item) =>
        item.kind === 'loss_confirmation' &&
        (item.line_id === lossKey || item.inbox_id === lossKey),
    )
    if (match) lossItem.value = match
  },
  { immediate: true },
)

async function answerLoss(decision: 'confirmed' | 'rejected'): Promise<void> {
  const item = lossItem.value
  if (!item || !item.line_id || lossBusy.value) return
  lossBusy.value = true
  try {
    await confirmLoss(item.line_id, decision)
    actionNotice.value = {
      tone: 'success',
      text:
        decision === 'confirmed'
          ? '已确认遗失：明细转「已关闭（遗失）」，设备转「已弃用」。'
          : '已拒绝遗失登记，明细回到「已出库」，等待库管进一步处理。',
    }
    lossItem.value = null
    clearLossQuery()
    await refresh()
  } catch (caught) {
    const error = toApiError(caught)
    actionNotice.value = { tone: 'danger', text: errorReason(error), next: nextFor(error.code) }
    if (isConflictError(error)) {
      lossItem.value = null
      clearLossQuery()
      await refresh()
    }
  } finally {
    lossBusy.value = false
  }
}
const lossDrawerOpen = computed({
  get: () => lossItem.value !== null,
  set: (value: boolean) => {
    if (!value) {
      lossItem.value = null
      clearLossQuery()
    }
  },
})

const pendingAction = ref<PendingAction | null>(null)
const actionBusy = ref(false)
const busyLineId = ref<string | null>(null)
const reopening = ref(false)
const pendingBatch = computed(
  () =>
    detail.value?.batches.find((batch) => batch.request.request_status === 'pending_approval') ??
    null,
)
const canAppend = computed(
  () =>
    isLead.value &&
    detail.value?.project.project_status === 'active' &&
    pendingBatch.value === null,
)
/** Latest rejected batch (initial or supplement): offers 修改后重提 (CR-14). */
const rejectedRequest = computed(
  () =>
    detail.value?.batches.find((batch) => batch.request.request_status === 'rejected')?.request ??
    null,
)
const actionNotice = ref<Notice | null>(null)

watch(selectedId, () => {
  actionNotice.value = null
})

watch(
  () => auth.currentUserId,
  () => {
    actionNotice.value = null
    pendingAction.value = null
    void loadList()
    if (selectedId.value) void loadDetail()
  },
)

const confirmOpen = computed({
  get: () => pendingAction.value !== null,
  set: (value: boolean) => {
    if (!value && !actionBusy.value) pendingAction.value = null
  },
})

const confirmTitle = computed(() =>
  pendingAction.value?.kind === 'complete' ? '标记拍摄完毕' : '取消预约明细',
)

const confirmDescription = computed(() => {
  if (pendingAction.value?.kind === 'complete') {
    return `${project.value?.name ?? ''} · ${project.value?.project_code ?? ''}`
  }
  if (pendingAction.value?.kind === 'cancel') {
    return `${pendingAction.value.line.asset.asset_code} · ${pendingAction.value.line.asset.type_name}`
  }
  return ''
})

const confirmImpact = computed(() => {
  if (pendingAction.value?.kind === 'complete') {
    return '标记后项目进入「已完成」，由设备库管理员在归还验收中完成验收与归档；归档前不可再新增申请。'
  }
  return '取消后该明细变为「已取消」，并释放对应的档期占用；已出库设备不能取消。'
})

const confirmLabel = computed(() =>
  pendingAction.value?.kind === 'complete' ? '标记拍摄完毕' : '取消该明细',
)

const confirmCancelLabel = computed(() =>
  pendingAction.value?.kind === 'cancel' ? '返回' : '取消',
)

const confirmTone = computed<'primary' | 'danger'>(() =>
  pendingAction.value?.kind === 'cancel' ? 'danger' : 'primary',
)

function nextFor(code: string): string {
  switch (code) {
    case 'GATE_OPEN_LINES':
      return '先完成归还与验收，再标记拍摄完毕。'
    case 'PROJECT_STATE_INVALID':
      return '刷新后确认项目状态；只有活跃项目可以标记拍摄完毕。'
    case 'LINE_STATE_INVALID':
      return '刷新后重试；已出库设备请走归还或遗失流程。'
    case 'BATCH_STATE_INVALID':
      return '草稿清单请在立项填报中调整；已提交的批次由设备库管理员处理。'
    case 'FORBIDDEN':
      return '该操作仅项目设备负责人可执行；请让负责人登录后操作。'
    case 'DEMO_ERROR':
      return '服务暂时不可用；请稍后重试。'
    default:
      return '刷新后重试；若仍失败，请稍后再试或联系系统管理员。'
  }
}

async function refresh(): Promise<void> {
  await Promise.all([loadList(), selectedId.value ? loadDetail() : Promise.resolve()])
}

function retryAll(): void {
  ui.resetMode()
  void loadList()
  if (selectedId.value) void loadDetail()
}

function selectProject(projectId: string): void {
  if (selectedId.value === projectId) return
  void router.push({ path: '/projects', query: { id: projectId } })
}

function backToList(): void {
  void router.push({ path: '/projects' })
}

function openInboxItem(item: InboxItem): void {
  if (item.kind === 'reservation_disrupted') {
    void router.push({
      path: '/projects',
      query: { id: item.project_id, tab: 'lines' },
    })
    return
  }
  if (item.kind === 'loss_confirmation' || !item.line_id) {
    lossItem.value = item
    return
  }
  void router.push({
    path: '/projects',
    query: { id: item.project_id, confirm: item.line_id },
  })
}

function openFirstConfirmation(): void {
  if (!detail.value) return
  const projectId = detail.value.project.project_id
  const item = inboxItems.value.find(
    (entry) =>
      entry.project_id === projectId &&
      entry.kind === 'change_confirmation' &&
      Boolean(entry.line_id),
  )
  if (item) openInboxItem(item)
}

function openRequestDrawer(batch: Batch): void {
  requestDrawer.value = batch
}

function openHandoverDrawer(recordId: string): void {
  const entry = handoverDetails.value.find((item) => item.row.id === recordId)
  if (!entry) return
  handoverDrawer.value = entry
}

function askComplete(): void {
  if (!canComplete.value) return
  pendingAction.value = { kind: 'complete' }
}

function askCancel(line: BorrowLineView): void {
  if (busyLineId.value) return
  pendingAction.value = { kind: 'cancel', line }
}

async function onConfirm(): Promise<void> {
  const action = pendingAction.value
  if (!action || actionBusy.value) return
  actionBusy.value = true
  if (action.kind === 'cancel') busyLineId.value = action.line.line_id
  try {
    if (action.kind === 'complete') {
      if (!project.value) {
        pendingAction.value = null
        return
      }
      await markProjectCompleted(project.value.project_id)
      actionNotice.value = {
        tone: 'success',
        text: '已标记拍摄完毕：项目进入「已完成」，等待设备库管理员在归还验收中归档。',
      }
    } else {
      await cancelLine(action.line.line_id, action.line.revision)
      actionNotice.value = {
        tone: 'success',
        text: `已取消 ${action.line.asset.asset_code} 的未出库明细，并释放档期占用。`,
      }
    }
    pendingAction.value = null
    await refresh()
  } catch (caught) {
    const error = toApiError(caught)
    actionNotice.value = {
      tone: 'danger',
      text: errorReason(error),
      next: nextFor(error.code),
    }
    pendingAction.value = null
    if (isConflictError(error)) await refresh()
  } finally {
    actionBusy.value = false
    busyLineId.value = null
  }
}

/**
 * Reopen a rejected request in place: same request id, lines back to 待核查 and
 * the batch returns to approval. Only the project lead can do it (API-guarded).
 */
async function doReopen(requestId: string): Promise<void> {
  if (reopening.value) return
  reopening.value = true
  try {
    const batch = detail.value?.batches.find((item) => item.request.request_id === requestId)
    const targetMode = batch?.request.request_type === 'supplement' ? 'append' : 'create'
    await reopenRequestAsDraft(requestId, batch?.request.version)
    const projectId = detail.value?.project.project_id
    if (projectId) {
      void router.push({
        path: '/projects/new',
        query: { project: projectId, mode: targetMode, request: requestId },
      })
    }
  } catch (caught) {
    const error = toApiError(caught)
    actionNotice.value = {
      tone: 'danger',
      text: error.message,
      next: nextFor(error.code),
    }
    if (isConflictError(error)) await refresh()
  } finally {
    reopening.value = false
  }
}

/** Receipt for a P8 accept/reject: the drawer closes, so the page confirms the outcome. */
function onChangeDecided(payload: {
  decision: 'accepted' | 'rejected'
  lineId: string
  assetCode: string
}): void {
  actionNotice.value = {
    tone: 'success',
    text:
      payload.decision === 'accepted'
        ? `已接受调配：${payload.assetCode} 按原档期占用，本行回到待核查，管理员会重新核查。`
        : `已拒绝调配：本行回到待核查，管理员会重新协调可用实例。`,
  }
}

/* ---------------- 归还设备（唯一入口） ---------------- */

const returnOpen = ref(false)
const returnPicked = ref<string[]>([])
const returnLocation = ref('')
const returnEvidence = ref<Evidence[]>([])
const returnBusy = ref(false)
const returnEarlyOpen = ref(false)

/** Devices still out and not yet declared: the only things this drawer can submit. */
const returnableLines = computed(() =>
  projectLines.value.filter(
    (line) => line.line_status === 'checked_out' && line.return_id === null,
  ),
)

const returnPickedLines = computed(() =>
  returnableLines.value.filter((line) => returnPicked.value.includes(line.line_id)),
)

/** Before the planned end it is an early return: worth one confirmation, nothing more. */
const returnIsEarly = computed(() =>
  returnPickedLines.value.some((line) => line.planned_end > ui.today),
)

const returnGaps = computed<string[]>(() => {
  const gaps: string[] = []
  if (!returnPicked.value.length) gaps.push('勾选要归还的设备')
  if (!returnLocation.value.trim() && returnEvidence.value.length === 0) {
    gaps.push('归还地点或一张总体照片（二选一）')
  }
  return gaps
})

function openReturn(): void {
  returnPicked.value = returnableLines.value.map((line) => line.line_id)
  returnLocation.value = ''
  returnEvidence.value = []
  returnOpen.value = true
}

function toggleReturnPick(lineId: string): void {
  returnPicked.value = returnPicked.value.includes(lineId)
    ? returnPicked.value.filter((id) => id !== lineId)
    : [...returnPicked.value, lineId]
}

function toggleReturnAll(): void {
  const ids = returnableLines.value.map((line) => line.line_id)
  returnPicked.value =
    ids.length > 0 && ids.every((id) => returnPicked.value.includes(id)) ? [] : ids
}

function askSubmitReturn(): void {
  if (returnBusy.value || returnGaps.value.length) return
  if (returnIsEarly.value) {
    returnEarlyOpen.value = true
    return
  }
  void submitReturn()
}

async function submitReturn(): Promise<void> {
  if (returnBusy.value) return
  returnEarlyOpen.value = false
  returnBusy.value = true
  try {
    const result = await declareReturn(project.value?.project_id ?? '', returnPicked.value, {
      location_description: returnLocation.value.trim() || null,
      evidence_ids: returnEvidence.value.map((item) => item.evidence_id),
    })
    actionNotice.value = {
      tone: 'success',
      text: `已提交归还申报 ${result.count} 件，请把设备送到 ${
        returnLocation.value.trim() || '所填位置'
      }，库管在交接台签收后进入验收。`,
    }
    returnOpen.value = false
    await refresh()
  } catch (caught) {
    const error = toApiError(caught)
    actionNotice.value = {
      tone: 'danger',
      text: errorReason(error),
      next: nextFor(error.code),
    }
    if (isConflictError(error)) {
      returnOpen.value = false
      await refresh()
    }
  } finally {
    returnBusy.value = false
  }
}

const errorVariant = computed<StateVariant>(() => {
  const code = listError.value?.code
  return code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN' ? 'forbidden' : 'error'
})

const errorNext = computed(() => {
  const code = listError.value?.code
  if (code === 'NOT_FOUND') return '返回项目列表，重新选择一个项目。'
  if (code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN') {
    return '该页需要项目成员身份或设备库管理员角色；请使用具备权限的账号登录。'
  }
  return '重试一次；若仍失败，请稍后再试或联系系统管理员。'
})

const detailErrorVariant = computed<StateVariant>(() => {
  const code = detailError.value?.code
  return code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN' ? 'forbidden' : 'error'
})

const detailErrorNext = computed(() => {
  const code = detailError.value?.code
  if (code === 'NOT_FOUND') return '返回项目列表，重新选择一个项目。'
  if (code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN') {
    return '只有项目成员，以及有在办业务的设备库管理员可以查看；请从左侧选择你有身份的项目。'
  }
  return '重试一次；若仍失败，请稍后再试或联系系统管理员。'
})

const showEmpty = computed(
  () => ui.mode === 'empty' || (listEmpty.value && !selectedId.value),
)

const pageReady = computed(() => {
  if (listError.value) return true
  if (!listReady.value) return false
  if (selectedId.value) {
    if (detailError.value) return true
    return detailReady.value
  }
  return true
})

const narrow = useNarrow()
</script>

<template>
  <div class="gf-page p6" :data-ready="pageReady ? 'true' : 'false'" data-screen="P6">
    <StatePanel v-if="listSkeleton && !listData" variant="loading" :rows="6" />

    <StatePanel
      v-else-if="listError"
      :variant="errorVariant"
      :reason="errorReason(listError)"
      :next="errorNext"
      @retry="retryAll"
    />

    <div v-else-if="showEmpty" class="p6__empty">
      <StatePanel
        variant="empty"
        title="还没有项目"
        reason="当前账号下没有负责、参与或已归档的项目。"
        next="新建立项，提交第一份设备清单。"
        :show-retry="false"
      />
      <RouterLink
        v-if="!narrow"
        to="/projects/new"
        class="gf-btn gf-btn--primary"
      >
        <AppIcon name="plus" :size="14" />
        新建立项
      </RouterLink>
    </div>

    <div v-else-if="listData" class="p6__body">
      <aside class="p6__list" :class="{ 'is-hidden': narrow && selectedId }">
        <header class="p6__list-head">
          <div class="p6__list-title">
            <h1 class="gf-display">项目工作台</h1>
          </div>
          <RouterLink
            v-if="!narrow"
            to="/projects/new"
            class="gf-btn gf-btn--primary gf-btn--sm"
            data-testid="p6-new"
          >
            <AppIcon name="plus" :size="14" />
            新建立项
          </RouterLink>
        </header>

        <nav class="p6__groups" aria-label="项目分组">
          <section class="p6__group">
            <h2 class="p6__group-title">
              <span>我负责</span>
              <span class="p6__count gf-num">{{ leadProjects.length }}</span>
            </h2>
            <ul v-if="leadProjects.length" class="p6__items">
              <li v-for="item in leadProjects" :key="item.project_id">
                <ProjectListItem
                  :project="item"
                  :request="requestOf(item.project_id)"
                  :role-label="roleLabelFor(item)"
                  :selected="selectedId === item.project_id"
                  @select="selectProject"
                />
              </li>
            </ul>
            <p v-else class="p6__group-empty">没有由你负责的项目。</p>
          </section>

          <section class="p6__group">
            <h2 class="p6__group-title">
              <span>我参与</span>
              <span class="p6__count gf-num">{{ participantProjects.length }}</span>
            </h2>
            <ul v-if="participantProjects.length" class="p6__items">
              <li v-for="item in participantProjects" :key="item.project_id">
                <ProjectListItem
                  :project="item"
                  :request="requestOf(item.project_id)"
                  :role-label="roleLabelFor(item)"
                  :selected="selectedId === item.project_id"
                  @select="selectProject"
                />
              </li>
            </ul>
            <p v-else class="p6__group-empty">没有你参与的项目。</p>
          </section>

          <section class="p6__group">
            <h2 class="p6__group-title">
              <span>待我确认</span>
              <span class="p6__count gf-num">{{ inboxItems.length }}</span>
            </h2>
            <ul v-if="inboxItems.length" class="p6__items">
              <li v-for="item in inboxItems" :key="item.inbox_id">
                <button
                  v-if="!narrow"
                  type="button"
                  class="p6__inbox"
                  @click="openInboxItem(item)"
                >
                  <span class="p6__inbox-top">
                    <StatusBadge
                      :tone="INBOX_KIND_TONE[item.kind]"
                      :label="INBOX_KIND_LABELS[item.kind]"
                      size="sm"
                    />
                    <span class="p6__inbox-time gf-num">
                      {{ formatDateTime(item.created_at) }}
                    </span>
                  </span>
                  <span class="p6__inbox-summary">{{ item.summary }}</span>
                  <span class="p6__inbox-detail">{{ item.detail }}</span>
                  <span class="p6__inbox-go">
                    去确认
                    <AppIcon name="arrow-right" :size="14" />
                  </span>
                </button>
                <div v-else class="p6__inbox is-static">
                  <span class="p6__inbox-top">
                    <StatusBadge
                      :tone="INBOX_KIND_TONE[item.kind]"
                      :label="INBOX_KIND_LABELS[item.kind]"
                      size="sm"
                    />
                    <span class="p6__inbox-time gf-num">
                      {{ formatDateTime(item.created_at) }}
                    </span>
                  </span>
                  <span class="p6__inbox-summary">{{ item.summary }}</span>
                  <span class="p6__inbox-detail">{{ item.detail }}</span>
                </div>
              </li>
            </ul>
            <p v-else class="p6__group-empty">没有待你确认的变更。</p>
          </section>

          <section class="p6__group">
            <h2 class="p6__group-title">
              <span>已归档</span>
              <span class="p6__count gf-num">{{ archivedProjects.length }}</span>
            </h2>
            <ul v-if="archivedProjects.length" class="p6__items">
              <li v-for="item in archivedProjects" :key="item.project_id">
                <ProjectListItem
                  :project="item"
                  :request="requestOf(item.project_id)"
                  :role-label="roleLabelFor(item)"
                  :selected="selectedId === item.project_id"
                  archived
                  @select="selectProject"
                />
              </li>
            </ul>
            <p v-else class="p6__group-empty">还没有已归档的项目。</p>
          </section>
        </nav>
      </aside>

      <section
        class="p6__detail"
        :class="{ 'is-hidden': narrow && !selectedId }"
        data-testid="p6-detail"
      >
        <h1 v-if="narrow" class="gf-visually-hidden">项目工作台</h1>

        <StatePanel
          v-if="!selectedId && !narrow"
          variant="empty"
          title="从左侧选择一个项目"
          reason="选择后在这里查看概览、申请、设备明细、交接与验收和时间线。"
          next="也可以新建立项，在立项填报中填写设备清单。"
          :show-retry="false"
        />

        <template v-else-if="selectedId">
          <button
            v-if="narrow"
            type="button"
            class="gf-btn gf-btn--sm p6__back"
            @click="backToList"
          >
            <AppIcon name="chevron-right" :size="14" class="p6__back-icon" />
            项目列表
          </button>

          <StatePanel v-if="detailSkeleton && !detail" variant="loading" :rows="6" />

          <StatePanel
            v-else-if="detailError"
            :variant="detailErrorVariant"
            :reason="errorReason(detailError)"
            :next="detailErrorNext"
            @retry="retryAll"
          />

          <div v-else-if="!detail && detailPending" class="p6__pending" />

          <template v-else-if="detail">
            <header class="p6__detail-head">
              <div class="p6__detail-title">
                <h2 class="gf-display">{{ detail.project.name }}</h2>
                <span class="gf-code-chip">{{ detail.project.project_code }}</span>
                <StatusBadge
                  :tone="PROJECT_STATUS_TONE[detail.project.project_status]"
                  :label="`项目：${PROJECT_STATUS_LABELS[detail.project.project_status]}`"
                />
                <StatusBadge
                  v-if="currentRequest"
                  :tone="REQUEST_STATUS_TONE[currentRequest.request_status]"
                  :label="`申请：${REQUEST_STATUS_LABELS[currentRequest.request_status]} · ${REQUEST_TYPE_LABELS[currentRequest.request_type]}`"
                />
              </div>

              <p class="p6__detail-desc">{{ detail.project.description }}</p>

              <dl class="p6__meta">
                <div>
                  <dt>负责人</dt>
                  <dd>{{ leadName }}</dd>
                </div>
                <div>
                  <dt>档期</dt>
                  <dd class="gf-num">
                    {{ formatDateRange(detail.project.planned_start, detail.project.planned_end) }}
                  </dd>
                </div>
                <div>
                  <dt>成员</dt>
                  <dd><span class="gf-num">{{ detail.members.length }}</span> 人</dd>
                </div>
                <div>
                  <dt>我的身份</dt>
                  <dd>{{ myRoleLabel }}</dd>
                </div>
              </dl>

              <p
                v-if="detail.project.project_status === 'archived'"
                class="p6__readonly is-neutral"
              >
                <AppIcon name="lock" :size="14" />
                <span>项目已归档：本页只读，编号与履历保留，不可再新增申请。</span>
              </p>
              <p
                v-else-if="detail.project.project_status === 'completed'"
                class="p6__readonly is-neutral"
              >
                <AppIcon name="lock" :size="14" />
                <span>项目已完成：本页只读；归档由设备库管理员在归还验收页完成。</span>
              </p>
              <p v-else-if="!isLead" class="p6__readonly">
                <AppIcon name="lock" :size="14" />
                <span>
                  {{
                    managerNonMember
                      ? '你是设备库管理员但非项目成员：本页只读；审批请前往项目审批。'
                      : '你是本项目参与者：本页只读；清单调整请联系设备负责人。'
                  }}
                </span>
              </p>

              <div v-if="isLead || managerNonMember" class="p6__detail-actions">
                <template v-if="isLead">
                  <RouterLink
                    v-if="detail.project.project_status === 'draft' && !narrow"
                    :to="{
                      path: '/projects/new',
                      query: { project: detail.project.project_id },
                    }"
                    class="gf-btn gf-btn--primary gf-btn--sm"
                  >
                    <AppIcon name="plus" :size="14" />
                    继续填报
                  </RouterLink>
                  <RouterLink
                    v-if="canAppend && !narrow"
                    :to="{
                      path: '/projects/new',
                      query: { project: detail.project.project_id, mode: 'append' },
                    }"
                    class="gf-btn gf-btn--primary gf-btn--sm"
                    data-testid="p6-append"
                  >
                    <AppIcon name="plus" :size="14" />
                    追加借用
                  </RouterLink>
                  <button
                    v-if="
                      isLead &&
                      !narrow &&
                      detail.project.project_status !== 'archived' &&
                      returnableLines.length > 0
                    "
                    type="button"
                    class="gf-btn gf-btn--sm"
                    data-testid="p6-return"
                    @click="openReturn"
                  >
                    <AppIcon name="inbox" :size="14" />
                    归还设备
                  </button>
                  <button
                    v-if="detail.project.project_status === 'active' && !narrow"
                    type="button"
                    class="gf-btn gf-btn--sm"
                    :disabled="!canComplete"
                    :title="completeReason"
                    @click="askComplete"
                  >
                    <AppIcon name="check" :size="14" />
                    标记拍摄完毕
                  </button>
                  <button
                    v-if="rejectedRequest && !pendingBatch && detail.project.project_status !== 'archived' && !narrow"
                    type="button"
                    class="gf-btn gf-btn--sm"
                    :disabled="reopening"
                    @click="doReopen(rejectedRequest.request_id)"
                  >
                    {{ reopening ? '处理中…' : '修改后重提' }}
                  </button>
                  <RouterLink
                    v-if="!narrow && pendingBatch"
                    :to="{
                      path: '/projects/new',
                      query: {
                        project: detail.project.project_id,
                        mode: 'edit',
                        request: pendingBatch.request.request_id,
                      },
                    }"
                    class="gf-btn gf-btn--sm"
                    :title="editReason"
                    :aria-describedby="
                      detail.project.project_status === 'pending_approval' ? editReasonId : undefined
                    "
                    data-testid="p6-edit-pending"
                  >
                    修改清单
                  </RouterLink>
                </template>
                <RouterLink
                  v-if="managerNonMember && !narrow"
                  :to="{ path: '/admin/review', query: { project: detail.project.project_id } }"
                  class="gf-btn gf-btn--sm"
                >
                  前往项目审批
                  <AppIcon name="arrow-right" :size="14" />
                </RouterLink>
              </div>

              <p
                v-if="
                  isLead &&
                  !narrow &&
                  detail.project.project_status === 'active' &&
                  !canComplete
                "
                :id="editReasonId"
                class="p6__action-reason"
              >
                {{ completeReason }}
              </p>
              <p
                v-else-if="
                  isLead &&
                  !narrow &&
                  (detail.project.project_status === 'pending_approval' ||
                    detail.project.project_status === 'rejected')
                "
                :id="editReasonId"
                class="p6__action-reason"
              >
                {{ editReason }}
              </p>
            </header>

            <button
              v-if="isLead && detail.pending_confirmations > 0 && !narrow"
              type="button"
              class="p6__capsule"
              @click="openFirstConfirmation"
            >
              <AppIcon name="bell" :size="16" />
              <span>
                有 <strong class="gf-num">{{ detail.pending_confirmations }}</strong> 项调配等待你确认
              </span>
              <AppIcon name="chevron-right" :size="14" />
            </button>
            <p
              v-else-if="isLead && detail.pending_confirmations > 0"
              class="p6__capsule is-static"
            >
              <AppIcon name="bell" :size="16" />
              <span>
                有 <span class="gf-num">{{ detail.pending_confirmations }}</span> 项调配待确认
              </span>
            </p>

            <p
              v-if="actionNotice"
              class="p6__notice"
              :class="`is-${actionNotice.tone}`"
              :role="actionNotice.tone === 'danger' ? 'alert' : 'status'"
            >
              <AppIcon
                :name="actionNotice.tone === 'danger' ? 'alert' : 'check'"
                :size="16"
              />
              <span class="p6__notice-body">
                <strong>{{ actionNotice.text }}</strong>
                <span v-if="actionNotice.next" class="p6__notice-next">
                  {{ actionNotice.next }}
                </span>
              </span>
              <button
                type="button"
                class="gf-icon-btn"
                aria-label="关闭提示"
                @click="actionNotice = null"
              >
                <AppIcon name="close" :size="14" />
              </button>
            </p>

            <ProjectTabs
              v-model="activeTab"
              :tabs="tabs"
              id-base="p6"
              label="项目详情分区"
            />

            <div
              :id="`p6-panel-${activeTab}`"
              class="p6__panel"
              role="tabpanel"
              :aria-labelledby="`p6-tab-${activeTab}`"
              tabindex="0"
            >
              <OverviewTab
                v-if="activeTab === 'overview'"
                :detail="detail"
                :lead-name="leadName"
                :batch-progress="batchProgress"
              />
              <RequestsTab
                v-else-if="activeTab === 'requests'"
                :batches="detail.batches"
                :can-edit="isLead && detail.project.project_status !== 'archived'"
                :narrow="narrow"
                :reopening="reopening"
                @view="openRequestDrawer"
                @reopen="doReopen"
              />
              <LinesTab
                v-else-if="activeTab === 'lines'"
                :batches="detail.batches"
                :can-act="canAct"
                :narrow="narrow"
                :busy-line-id="busyLineId"
                @cancel="askCancel"
              />
              <HandoverTab
                v-else-if="activeTab === 'handover'"
                :rows="handoverRows"
                @view="openHandoverDrawer"
              />
              <TimelineTab v-else :events="timelineEvents" />
            </div>
          </template>
        </template>
      </section>
    </div>

    <div v-else class="p6__pending" />

    <Drawer
      v-model="requestDrawerOpen"
      :title="
        requestDrawer
          ? `申请详情 · ${requestDrawer.request.request_id}`
          : '申请详情'
      "
      :description="
        requestDrawer
          ? `${REQUEST_STATUS_LABELS[requestDrawer.request.request_status]} · ${REQUEST_TYPE_LABELS[requestDrawer.request.request_type]}`
          : ''
      "
      width="560px"
    >
      <template v-if="requestDrawer">
        <dl class="p6__drawer-meta">
          <div>
            <dt>提交人</dt>
            <dd>{{ nameOf(requestDrawer.request.submitted_by) }}</dd>
          </div>
          <div>
            <dt>提交时间</dt>
            <dd class="gf-num">{{ formatDateTime(requestDrawer.request.submitted_at) }}</dd>
          </div>
          <div>
            <dt>清单版本</dt>
            <dd class="gf-mono">v{{ requestDrawer.request.version }}</dd>
          </div>
          <div>
            <dt>决定时间</dt>
            <dd class="gf-num">{{ formatDateTime(requestDrawer.request.decided_at) }}</dd>
          </div>
          <div v-if="requestDrawer.request.reject_reason" class="p6__drawer-wide">
            <dt>驳回原因</dt>
            <dd>{{ requestDrawer.request.reject_reason }}</dd>
          </div>
        </dl>

        <div class="gf-table-wrap" role="region" tabindex="0" aria-label="申请明细">
          <table class="gf-table">
            <thead>
              <tr>
                <th scope="col">资产编号</th>
                <th scope="col">状态</th>
                <th scope="col">计划档期</th>
                <th scope="col">核查</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="line in requestDrawer.lines" :key="line.line_id">
                <td><span class="gf-code-chip">{{ line.asset.asset_code }}</span></td>
                <td>
                  <StatusBadge
                    :tone="LINE_STATUS_TONE[line.line_status]"
                    :label="LINE_STATUS_LABELS[line.line_status]"
                    size="sm"
                  />
                </td>
                <td>
                  <span class="gf-num">
                    {{ formatDateRange(line.planned_start, line.planned_end) }}
                  </span>
                </td>
                <td>
                  <StatusBadge
                    :tone="REVIEW_RESULT_TONE[line.review_result]"
                    :label="REVIEW_RESULT_LABELS[line.review_result]"
                    size="sm"
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </Drawer>

    <Drawer
      v-model="handoverDrawerOpen"
      title="交接记录详情"
      :description="handoverDrawer?.row.assetCode ?? ''"
      width="480px"
    >
      <template v-if="handoverDrawer">
        <dl class="p6__drawer-meta">
          <div>
            <dt>交接类型</dt>
            <dd>{{ handoverDrawer.row.kind }}</dd>
          </div>
          <div>
            <dt>时间</dt>
            <dd class="gf-num">{{ formatDateTime(handoverDrawer.row.occurredAt) }}</dd>
          </div>
          <div>
            <dt>操作人</dt>
            <dd>{{ handoverDrawer.row.operator }}</dd>
          </div>
          <div>
            <dt>位置</dt>
            <dd>{{ handoverDrawer.location }}</dd>
          </div>
          <div>
            <dt>证据</dt>
            <dd>
              <img
                v-if="handoverDrawer.evidenceRef || handoverDrawer.evidenceId"
                class="p6__evidence-thumb"
                :src="assetSrc(handoverDrawer.evidenceRef ?? '', handoverDrawer.evidenceId ?? undefined)"
                alt="交接留证照片"
                loading="lazy"
              />
              <template v-else>—</template>
            </dd>
          </div>
          <div>
            <dt>验收结论</dt>
            <dd>{{ handoverDrawer.row.result }}</dd>
          </div>
          <div>
            <dt>损坏等级</dt>
            <dd>{{ handoverDrawer.row.damage }}</dd>
          </div>
          <div class="p6__drawer-wide">
            <dt>验收备注</dt>
            <dd>{{ handoverDrawer.note || '—' }}</dd>
          </div>
        </dl>
      </template>
    </Drawer>

    <Drawer
      v-model="lossDrawerOpen"
      title="遗失关闭确认"
      :description="lossItem?.summary ?? ''"
      width="480px"
    >
      <template v-if="lossItem">
        <p class="p6__loss-detail">{{ lossItem.detail }}</p>
        <p class="gf-hint">
          确认后这台设备转「已关闭（遗失）」，设备转「已弃用」，编号保留；拒绝则回到「已出库」，由库管继续追。
        </p>
      </template>
      <template #footer>
        <button
          type="button"
          class="gf-btn"
          :disabled="lossBusy"
          @click="answerLoss('rejected')"
        >
          拒绝
        </button>
        <button
          type="button"
          class="gf-btn gf-btn--danger"
          :disabled="lossBusy"
          @click="answerLoss('confirmed')"
        >
          {{ lossBusy ? '处理中…' : '确认遗失' }}
        </button>
      </template>
    </Drawer>

    <Drawer
      v-model="returnOpen"
      title="归还设备"
      description="勾选要归还的设备，填一个归还地点或传一张总体照片；库管签收后进入验收。"
      width="560px"
    >
      <div class="p6__return">
        <div class="p6__return-head">
          <span class="gf-hint">待归还 <span class="gf-num">{{ returnableLines.length }}</span> 件</span>
          <button type="button" class="gf-btn gf-btn--sm" @click="toggleReturnAll">
            {{ returnPicked.length === returnableLines.length && returnableLines.length > 0
              ? '取消全选'
              : '全选' }}
          </button>
        </div>

        <p v-if="!returnableLines.length" class="gf-hint">没有待归还的设备。</p>
        <ul v-else class="p6__return-list">
          <li v-for="line in returnableLines" :key="line.line_id">
            <label class="p6__return-item">
              <input
                type="checkbox"
                class="p6__return-check"
                :checked="returnPicked.includes(line.line_id)"
                @change="toggleReturnPick(line.line_id)"
              />
              <span class="gf-code-chip">{{ line.asset.asset_code }}</span>
              <span class="p6__return-model">{{ line.asset.type_name }}</span>
              <span class="gf-num p6__return-dates">
                {{ formatDateRange(line.planned_start, line.planned_end) }}
              </span>
            </label>
          </li>
        </ul>

        <div class="gf-field">
          <label class="gf-label" for="p6-return-location">归还地点</label>
          <input
            id="p6-return-location"
            v-model="returnLocation"
            class="gf-input"
            type="text"
            placeholder="例如：库房前台 / B 柜-第 1 层"
          />
        </div>
        <div class="gf-field">
          <span class="gf-label">总体照片（与地点二选一）</span>
          <EvidenceUploader
            v-model="returnEvidence"
            purpose="handover_general"
            label="归还总体照片"
            hint="一张覆盖本批设备的照片即可。"
            :max="5"
          />
        </div>

        <p v-if="returnIsEarly" class="p6__return-note">
          有设备的档期还没结束，提交后档期立即释放；还要继续用的话，到期前再提交归还即可。
        </p>
      </div>

      <template #footer>
        <span v-if="returnGaps.length" class="p6__return-gaps">还缺：{{ returnGaps.join('；') }}</span>
        <button type="button" class="gf-btn" @click="returnOpen = false">取消</button>
        <button
          type="button"
          class="gf-btn gf-btn--primary"
          data-testid="p6-return-submit"
          :disabled="returnBusy || returnGaps.length > 0"
          @click="askSubmitReturn"
        >
          {{ returnBusy ? '提交中…' : `提交归还（${returnPicked.length} 件）` }}
        </button>
      </template>
    </Drawer>

    <ActionDialog
      v-model="returnEarlyOpen"
      title="确认提前归还？"
      :description="`${returnPicked.length} 件设备还没到计划归还日期。`"
      confirm-label="仍然提前归还"
      :busy="returnBusy"
      @confirm="submitReturn"
    >
      <p class="gf-hint">
        提前归还后档期立即释放，其他项目可以占用这些设备；库管签收后进入归还验收。若只是暂时不用，可以到期前再提交。
      </p>
    </ActionDialog>

    <ConfirmDialog
      v-model:open="confirmOpen"
      :title="confirmTitle"
      :description="confirmDescription"
      :impact="confirmImpact"
      :confirm-label="confirmLabel"
      :cancel-label="confirmCancelLabel"
      :tone="confirmTone"
      :busy="actionBusy"
      @confirm="onConfirm"
    />

    <ConfirmDrawer v-if="hasConfirm" @decided="onChangeDecided" />
  </div>
</template>

<style scoped>
.p6 {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xl);
  min-width: 0;
}

.p6__empty {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--gf-space-md);
}

.p6__body {
  display: grid;
  grid-template-columns: minmax(280px, 340px) minmax(0, 1fr);
  gap: var(--gf-space-xl);
  align-items: start;
}

.p6__list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  min-width: 0;
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.p6__list-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
}

.p6__list-title {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.p6__groups {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
}

.p6__group-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  padding-bottom: var(--gf-space-xs);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
}

.p6__count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: var(--gf-icon-size-lg);
  height: var(--gf-icon-size-lg);
  padding: 0 var(--gf-space-xs);
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
  font-family: var(--gf-font-mono);
  font-size: var(--gf-text-badge);
  line-height: 1;
}

.p6__items {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  padding-top: var(--gf-space-xs);
}

.p6__group-empty {
  padding: var(--gf-space-sm) var(--gf-space-md);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-muted);
}

.p6__inbox {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  width: 100%;
  padding: var(--gf-space-md);
  border: 0;
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-ink);
  text-align: left;
}

.p6__inbox:hover {
  background-color: var(--gf-color-surface-soft);
}

.p6__inbox.is-static {
  background-color: var(--gf-color-surface-soft);
}

.p6__inbox-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.p6__inbox-time {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.p6__inbox-summary {
  font-weight: var(--gf-weight-semibold);
}

.p6__inbox-detail {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  overflow-wrap: anywhere;
}

.p6__inbox-go {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  margin-top: var(--gf-space-xs);
  color: var(--gf-color-primary-ink);
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-semibold);
}

.p6__inbox-hint {
  margin-top: var(--gf-space-xs);
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.p6__detail {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  min-width: 0;
}

.p6__back {
  align-self: flex-start;
}

.p6__back-icon {
  transform: rotate(180deg);
}

.p6__detail-head {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.p6__detail-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.p6__detail-desc {
  max-width: 72ch;
  color: var(--gf-color-ink-secondary);
}

.p6__meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gf-space-md) var(--gf-space-xl);
  margin: 0;
}

.p6__meta > div {
  display: flex;
  align-items: baseline;
  gap: var(--gf-space-sm);
  min-width: 0;
}

.p6__meta dt {
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  color: var(--gf-color-ink-secondary);
}

.p6__meta dd {
  margin: 0;
  color: var(--gf-color-ink);
}

.p6__readonly {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
  font-size: var(--gf-text-micro);
}

.p6__readonly.is-neutral {
  background-color: var(--gf-color-neutral-bg);
  color: var(--gf-color-neutral-ink);
}

.p6__detail-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.p6__action-reason {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.p6__capsule {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-sm);
  align-self: flex-start;
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-medium);
}

.p6__capsule.is-static {
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
}

.p6__notice {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success-ink);
}

.p6__notice.is-danger {
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.p6__notice-body {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
  flex: 1 1 auto;
}

.p6__notice-next {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.p6__panel {
  min-width: 0;
}

.p6__pending {
  min-height: 180px;
}

.p6__drawer-meta {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: var(--gf-space-md) var(--gf-space-lg);
  margin: 0 0 var(--gf-space-lg);
}

.p6__drawer-meta > div {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.p6__drawer-meta dt {
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  color: var(--gf-color-ink-secondary);
}

.p6__drawer-meta dd {
  margin: 0;
  color: var(--gf-color-ink);
  overflow-wrap: anywhere;
}

.p6__drawer-wide {
  grid-column: 1 / -1;
}

.p6__evidence-thumb {
  display: block;
  width: 100%;
  max-width: 220px;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
}

.p6__loss-detail {
  margin-bottom: var(--gf-space-md);
  color: var(--gf-color-ink);
}

.p6__loss-note {
  margin-bottom: var(--gf-space-lg);
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

@media (max-width: 1279px) {
  .p6__body {
    grid-template-columns: minmax(260px, 300px) minmax(0, 1fr);
  }
}

@media (max-width: 1023px) {
  .p6__body {
    grid-template-columns: minmax(0, 1fr);
  }

  .p6__list {
    max-width: none;
  }
}

@media (max-width: 768px) {
  .p6 {
    gap: var(--gf-space-lg);
  }

  .p6__list.is-hidden,
  .p6__detail.is-hidden {
    display: none;
  }

  .p6__list {
    padding: var(--gf-space-md);
  }

  .p6__detail-head {
    padding: var(--gf-space-md);
  }

  .p6__meta {
    flex-direction: column;
    gap: var(--gf-space-sm);
  }

  .p6__drawer-meta {
    grid-template-columns: minmax(0, 1fr);
  }

  .p6__capsule {
    align-self: stretch;
  }
}

/* ---------- Return drawer (single entry for all returns) ---------- */

.p6__return {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
}

.p6__return-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.p6__return-list {
  display: flex;
  flex-direction: column;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  overflow: hidden;
}

.p6__return-list li + li {
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.p6__return-item {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  min-height: var(--gf-control-height-touch);
  padding: var(--gf-space-xs) var(--gf-space-md);
  cursor: pointer;
}

.p6__return-item:hover {
  background-color: var(--gf-color-surface-soft);
}

.p6__return-check {
  flex: none;
  width: 16px;
  height: 16px;
  accent-color: var(--gf-color-primary);
}

.p6__return-model {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.p6__return-dates {
  flex: none;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
}

.p6__return-note {
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
  font-size: var(--gf-text-micro);
}

.p6__return-gaps {
  margin-right: auto;
  color: var(--gf-color-danger);
  font-size: var(--gf-text-badge);
}

@media (max-width: 768px) {
  .p6__return-item {
    flex-wrap: wrap;
  }
}
</style>
