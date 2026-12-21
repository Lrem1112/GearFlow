import type {
  AccessoryCheckSnapshot,
  AccessoryInput,
  AccessoryItem,
  AdminOverview,
  AdminTodoItem,
  AdminTodoKind,
  AdminTodoPage,
  AmendInspectionInput,
  AssetDetail,
  AssetView,
  AuditAction,
  Batch,
  BatchGate,
  BorrowLine,
  BorrowLineView,
  BorrowRequest,
  CategorySpecs,
  CheckoutProof,
  CompatibilityResult,
  ConflictInfo,
  CreateAccountInput,
  CreateAssetInput,
  CreateProjectInput,
  DisruptionStatus,
  DisruptionTriggerType,
  EmergencySwapInput,
  EmergencySwapRecord,
  EmergencySwapResult,
  EquipmentInstance,
  EquipmentType,
  Evidence,
  GateItem,
  HandoverRecord,
  InboxItem,
  InspectionInput,
  InspectionRecord,
  LeadConfirmation,
  LeadDecision,
  LineHandoverView,
  Project,
  ProjectDetail,
  ProjectFilter,
  ProjectMemberView,
  ReceiveInput,
  ReportInternalDamageInput,
  RequestStatus,
  ReservationDisruption,
  ReservationView,
  ResubmitRequestInput,
  RetireDeviceInput,
  ReturnDeclarationView,
  SubmitProjectApplicationInput,
  SubmitProjectApplicationResult,
  SubmitSupplementInput,
  Suggestion,
  SuggestResponse,
  AiRequestSettings,
  UpdateAccountInput,
  UpdatePendingRequestInput,
  UploadEvidenceInput,
  User,
  VideoMode,
} from '../types/entities'
import type { SeedData } from '../mock/types'
import { useAuthStore } from '../stores/auth'
import { useDataStore } from '../stores/data'
import { useUiStore } from '../stores/ui'
import {
  LINE_STATUS_LABELS,
  PHYSICAL_STATUS_LABELS,
  PROJECT_STATUS_LABELS,
  REQUEST_STATUS_LABELS,
  RETIRE_KIND_LABELS,
} from '../types/labels'
import { ApiError } from './errors'

/** Fixed mock latency: long enough to show the skeleton (>300ms), short enough to click through. */
const MOCK_LATENCY_MS = 520

const REQUEST_ORDER: Record<RequestStatus, number> = {
  pending_approval: 0,
  in_progress: 1,
  approved: 2,
  rejected: 3,
  completed: 4,
  cancelled: 5,
  draft: 6,
}

const TERMINAL_LINE_STATUSES: ReadonlyArray<BorrowLine['line_status']> = [
  'inspected',
  'cancelled',
  'closed_lost',
  'rejected',
]

function sleep(ms: number = MOCK_LATENCY_MS): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms)
  })
}

function demoNow(): string {
  const now = new Date()
  const pad = (value: number): string => String(value).padStart(2, '0')
  return `${currentDemoDate()}T${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}+08:00`
}

function nextId(prefix: string, ids: string[]): string {
  let max = 0
  for (const id of ids) {
    const match = /(\d+)$/.exec(id)
    if (match && match[1]) max = Math.max(max, Number(match[1]))
  }
  return `${prefix}-${String(max + 1).padStart(4, '0')}`
}

function overlaps(
  aStart: string,
  aEnd: string,
  bStart: string,
  bEnd: string,
): boolean {
  return aStart <= bEnd && bStart <= aEnd
}

/* ------------------------------------------------------------------ *
 * Demo four-state gate: the ui store decides, never randomness.
 * ------------------------------------------------------------------ */

async function gateRead(): Promise<void> {
  const ui = useUiStore()
  if (ui.mode === 'loading') {
    // Never resolves: the skeleton is the intended state.
    await new Promise<void>(() => {
      /* keep pending */
    })
  }
  if (ui.mode === 'error') {
    await sleep()
    throw new ApiError('DEMO_ERROR', '数据暂时没有加载成功，请稍后重试')
  }
  if (ui.mode === 'forbidden') {
    await sleep()
    throw new ApiError('DEMO_FORBIDDEN', '当前身份无权查看这部分内容，请切换有权限的账号')
  }
}

async function gateWrite(): Promise<void> {
  const ui = useUiStore()
  if (ui.mode === 'error') {
    await sleep()
    throw new ApiError('DEMO_ERROR', '提交没有成功，请稍后重试')
  }
  if (ui.mode === 'forbidden') {
    await sleep()
    throw new ApiError('DEMO_FORBIDDEN', '当前身份无权执行该操作，请切换有权限的账号')
  }
}

async function read<T>(producer: () => T): Promise<T> {
  await gateRead()
  await sleep()
  return producer()
}

async function write<T>(producer: () => T): Promise<T> {
  await gateWrite()
  await sleep()
  return producer()
}

/* ------------------------------------------------------------------ *
 * Lookups
 * ------------------------------------------------------------------ */

function store(): SeedData {
  return useDataStore().state
}

function actor(): User {
  const auth = useAuthStore()
  const user = auth.currentUser
  if (!user) throw new ApiError('AUTH_REQUIRED', '请先登录')
  if (!user.enabled) throw new ApiError('AUTH_ACCOUNT_DISABLED', '账号已停用，请联系系统管理员')
  return user
}

function requireManager(): User {
  const user = actor()
  if (user.system_role !== 'equipment_manager') {
    throw new ApiError('FORBIDDEN', '仅设备库管理员可以执行该操作')
  }
  return user
}

function requireSystemAdmin(): User {
  const user = actor()
  if (user.system_role !== 'system_admin') {
    throw new ApiError('FORBIDDEN', '仅系统管理员可以管理账号')
  }
  return user
}

function userName(s: SeedData, userId: string | null): string {
  if (!userId) return '—'
  return s.users.find((item) => item.user_id === userId)?.display_name ?? '未知账号'
}

function findProject(s: SeedData, projectId: string): Project {
  const project = s.projects.find((item) => item.project_id === projectId)
  if (!project) throw new ApiError('NOT_FOUND', `项目 ${projectId} 不存在`)
  return project
}

function findRequest(s: SeedData, requestId: string): BorrowRequest {
  const request = s.borrow_requests.find((item) => item.request_id === requestId)
  if (!request) throw new ApiError('NOT_FOUND', `申请 ${requestId} 不存在`)
  return request
}

function findLine(s: SeedData, lineId: string): BorrowLine {
  const line = s.borrow_lines.find((item) => item.line_id === lineId)
  if (!line) throw new ApiError('NOT_FOUND', `明细 ${lineId} 不存在`)
  return line
}

function findInstance(s: SeedData, instanceId: string): EquipmentInstance {
  const instance = s.equipment_instances.find((item) => item.instance_id === instanceId)
  if (!instance) throw new ApiError('NOT_FOUND', `设备实例 ${instanceId} 不存在`)
  return instance
}

function findEvidence(s: SeedData, evidenceId: string): Evidence {
  const item = s.evidence.find((entry) => entry.evidence_id === evidenceId)
  if (!item) throw new ApiError('NOT_FOUND', `证据 ${evidenceId} 不存在`)
  return item
}

function projectOfRequest(s: SeedData, requestId: string): Project {
  const request = findRequest(s, requestId)
  return findProject(s, request.project_id)
}

function isProjectMember(s: SeedData, projectId: string, userId: string): boolean {
  return s.project_members.some(
    (member) => member.project_id === projectId && member.user_id === userId,
  )
}

/** 未终结的明细状态：只要还有一条，该项目就算有在办业务。 */
const OPEN_LINE_STATUSES: ReadonlyArray<BorrowLine['line_status']> = [
  'pending_review',
  'awaiting_confirmation',
  'ready_for_checkout',
  'checked_out',
  'awaiting_inspection',
]

/** 项目是否仍有在办业务：待审批次、未终结的借用明细，或已完成待归档。 */
function projectHasOpenBusiness(s: SeedData, projectId: string): boolean {
  const project = findProject(s, projectId)
  // 已完成（待归档）对库管仍是在办业务：归档是库管在归还验收页的最后一步。
  if (project.project_status === 'completed') return true
  const requests = s.borrow_requests.filter((request) => request.project_id === projectId)
  if (requests.some((request) => request.request_status === 'pending_approval')) return true
  const requestIds = new Set(requests.map((request) => request.request_id))
  return s.borrow_lines.some(
    (line) => requestIds.has(line.request_id) && OPEN_LINE_STATUSES.includes(line.line_status),
  )
}

function requireProjectAccess(s: SeedData, projectId: string, user: User): Project {
  const project = findProject(s, projectId)
  if (isProjectMember(s, projectId, user.user_id)) return project
  // 库管可读「有在办业务」与「已归档」的项目：在办要经办、归档只读回看，其余不放宽为全部可读。
  const managerCanRead =
    projectHasOpenBusiness(s, projectId) || project.project_status === 'archived'
  if (user.system_role === 'equipment_manager' && managerCanRead) {
    return project
  }
  throw new ApiError(
    'FORBIDDEN',
    '你不是该项目成员；项目没有在办业务时，设备库管理员也不能查看项目工作台',
  )
}

function requireProjectLead(project: Project, user: User): void {
  if (project.equipment_lead_id !== user.user_id) {
    throw new ApiError('FORBIDDEN', '仅本项目设备负责人可以执行该操作')
  }
}

/** BR-10: equipment managers who lead the project cannot review, reallocate, approve or reject it. */
function requireNonLeadManager(project: Project, user: User): void {
  if (user.system_role !== 'equipment_manager') {
    throw new ApiError('FORBIDDEN', '需要设备库管理员权限才能执行该操作')
  }
  if (project.equipment_lead_id === user.user_id) {
    throw new ApiError('FORBIDDEN', '你是本项目设备负责人，不能核查、调配或审批本项目')
  }
}

function currentDemoDate(): string {
  return useUiStore().today
}

function ensureDisruptions(s: SeedData): ReservationDisruption[] {
  if (!s.reservation_disruptions) s.reservation_disruptions = []
  return s.reservation_disruptions
}

function ensureSwaps(s: SeedData): EmergencySwapRecord[] {
  if (!s.emergency_swaps) s.emergency_swaps = []
  return s.emergency_swaps
}

function openDisruptionForLine(s: SeedData, lineId: string): ReservationDisruption | null {
  return (
    ensureDisruptions(s).find((item) => item.line_id === lineId && item.status === 'open') ?? null
  )
}

/** ISSUE-17: mark future valid reservations of an unavailable device and notify project leads. */
function markAffectedReservations(
  s: SeedData,
  instanceId: string,
  triggerType: DisruptionTriggerType,
  reason: string,
  actorId: string,
): number {
  const today = currentDemoDate()
  const disruptions = ensureDisruptions(s)
  let marked = 0
  for (const reservation of s.reservations) {
    if (reservation.instance_id !== instanceId || reservation.reservation_status !== 'valid') {
      continue
    }
    const line = s.borrow_lines.find((item) => item.line_id === reservation.line_id)
    if (!line || line.line_status !== 'ready_for_checkout' || line.planned_end < today) {
      continue
    }
    const project = projectOfRequest(s, line.request_id)
    const assetCode = findInstance(s, instanceId).asset_code
    const existing = disruptions.find(
      (item) => item.reservation_id === reservation.reservation_id && item.status === 'open',
    )
    if (existing) {
      existing.trigger_event_type = triggerType
      existing.reason = reason
    } else {
      const disruptionId = nextId(
        'DSP',
        disruptions.map((item) => item.disruption_id),
      )
      disruptions.push({
        disruption_id: disruptionId,
        reservation_id: reservation.reservation_id,
        line_id: line.line_id,
        instance_id: instanceId,
        project_id: project.project_id,
        project_code: project.project_code,
        project_name: project.name,
        planned_start: line.planned_start,
        planned_end: line.planned_end,
        trigger_event_type: triggerType,
        reason,
        status: 'open',
        created_at: demoNow(),
        resolved_by: null,
        resolved_at: null,
        resolution_note: null,
      })
      s.inbox_items.push({
        inbox_id: nextId(
          'INB',
          s.inbox_items.map((item) => item.inbox_id),
        ),
        kind: 'reservation_disrupted',
        project_id: project.project_id,
        project_name: project.name,
        line_id: line.line_id,
        asset_code: assetCode,
        summary: `${assetCode} 预约受阻待协调`,
        detail: `设备因「${reason}」暂不可用，原档期 ${line.planned_start} 至 ${line.planned_end} 需协调等待维修或取消后追加替换。`,
        target_user_id: project.equipment_lead_id,
        status: 'pending',
        created_at: demoNow(),
      })
      appendAudit(
        s,
        actorId,
        'mark_affected',
        'line',
        line.line_id,
        `${assetCode} 未来预约 ${reservation.reservation_id} 标记受阻`,
      )
      marked += 1
    }
  }
  return marked
}

function closeDisruptionOnCancel(s: SeedData, lineId: string, actorId: string): void {
  const disruptions = ensureDisruptions(s)
  for (const disruption of disruptions) {
    if (disruption.line_id === lineId && disruption.status === 'open') {
      disruption.status = 'cancelled'
      disruption.resolved_by = actorId
      disruption.resolved_at = demoNow()
      disruption.resolution_note = '原未出库明细已取消'
    }
  }
  for (const item of s.inbox_items) {
    if (item.line_id === lineId && item.kind === 'reservation_disrupted' && item.status === 'pending') {
      item.status = 'handled'
    }
  }
}

/* ------------------------------------------------------------------ *
 * Read-model builders
 * ------------------------------------------------------------------ */

function assetView(s: SeedData, instanceId: string): AssetView {
  const instance = findInstance(s, instanceId)
  const type = s.equipment_types.find((item) => item.type_id === instance.type_id)
  if (!type) throw new ApiError('NOT_FOUND', `设备类型 ${instance.type_id} 不存在`)
  return {
    ...instance,
    type_name: type.name,
    category_code: type.category_code,
    fixed_category_attributes: type.fixed_category_attributes,
    structured_specs: type.structured_specs ?? null,
    spec_revision: type.spec_revision ?? 1,
  }
}

function conflictsForLine(s: SeedData, line: BorrowLine): ConflictInfo[] {
  const conflicts: ConflictInfo[] = []
  for (const reservation of s.reservations) {
    if (reservation.instance_id !== line.instance_id) continue
    if (reservation.reservation_status === 'released') continue
    if (reservation.line_id === line.line_id) continue
    if (!overlaps(line.planned_start, line.planned_end, reservation.start_date, reservation.end_date)) {
      continue
    }
    const otherLine = s.borrow_lines.find((item) => item.line_id === reservation.line_id)
    const otherRequest = otherLine
      ? s.borrow_requests.find((item) => item.request_id === otherLine.request_id)
      : undefined
    const project = otherRequest
      ? s.projects.find((item) => item.project_id === otherRequest.project_id)
      : undefined
    conflicts.push({
      instance_id: line.instance_id,
      project_id: project?.project_id ?? '—',
      project_name: project?.name ?? '未知项目',
      start_date: reservation.start_date,
      end_date: reservation.end_date,
      kind: 'reservation',
    })
  }

  const request = s.borrow_requests.find((item) => item.request_id === line.request_id)
  if (request && request.request_status === 'pending_approval') {
    for (const other of s.borrow_lines) {
      if (other.request_id !== line.request_id) continue
      if (other.line_id === line.line_id) continue
      if (other.instance_id !== line.instance_id) continue
      if (other.line_status !== 'pending_review' && other.line_status !== 'awaiting_confirmation') {
        continue
      }
      if (!overlaps(line.planned_start, line.planned_end, other.planned_start, other.planned_end)) {
        continue
      }
      const project = s.projects.find((item) => item.project_id === request.project_id)
      conflicts.push({
        instance_id: line.instance_id,
        project_id: request.project_id,
        project_name: project?.name ?? '未知项目',
        start_date: other.planned_start,
        end_date: other.planned_end,
        kind: 'request',
      })
    }
  }

  return conflicts
}

/** Newest-first handover trail for one line, with photos resolved for the screens. */
function handoverViews(s: SeedData, lineId: string): LineHandoverView[] {
  return s.handover_records
    .filter((record) => record.line_id === lineId)
    .sort((a, b) => b.occurred_at.localeCompare(a.occurred_at))
    .map((record) => {
      const ids =
        record.evidence_ids && record.evidence_ids.length > 0
          ? record.evidence_ids
          : record.evidence_id
            ? [record.evidence_id]
            : []
      return {
        record_id: record.record_id,
        kind: record.kind,
        operator_name: userName(s, record.operator_id),
        occurred_at: record.occurred_at,
        location_description: record.location_description,
        note: record.note ?? null,
        evidence: ids
          .map((id) => s.evidence.find((item) => item.evidence_id === id))
          .filter((item): item is Evidence => Boolean(item))
          .map((item) => ({
            evidence_id: item.evidence_id,
            object_reference: item.object_reference,
          })),
      }
    })
}

/** The reservation that currently governs a line: a live one first, otherwise the latest. */
function reservationView(s: SeedData, lineId: string): ReservationView | null {
  const rows = s.reservations.filter((item) => item.line_id === lineId)
  if (rows.length === 0) return null
  const live = rows.find((item) => item.reservation_status !== 'released') ?? rows[rows.length - 1]
  if (!live) return null
  return {
    reservation_id: live.reservation_id,
    start_date: live.start_date,
    end_date: live.end_date,
    reservation_status: live.reservation_status,
  }
}

function returnDeclarationView(
  s: SeedData,
  returnId: string | null,
): ReturnDeclarationView | null {
  if (!returnId) return null
  const declaration = s.return_declarations.find((item) => item.return_id === returnId)
  if (!declaration) return null
  return {
    ...declaration,
    evidence: declaration.evidence_ids.map((id) => ({
      evidence_id: id,
      object_reference: findEvidence(s, id).object_reference,
    })),
  }
}

/**
 * Accessories this line must give back. The checkout snapshot wins (a3 #19): the ledger
 * may be edited later, but a borrowed batch keeps the list it actually went out with.
 */
function accessoriesOfLine(s: SeedData, line: BorrowLine): AccessoryItem[] {
  const checkout = s.handover_records.find(
    (record) =>
      record.line_id === line.line_id &&
      record.kind === 'checkout' &&
      (record.accessory_checks?.length ?? 0) > 0,
  )
  if (checkout?.accessory_checks) {
    return checkout.accessory_checks.map((check) => ({
      accessory_id: check.accessory_id,
      instance_id: line.instance_id,
      name: check.name,
      unit: check.unit,
      expected_qty: check.expected_qty,
    }))
  }
  return s.accessory_items.filter((item) => item.instance_id === line.instance_id)
}

function lineView(s: SeedData, line: BorrowLine): BorrowLineView {
  const project = projectOfRequest(s, line.request_id)
  return {
    ...line,
    asset: assetView(s, line.instance_id),
    lead_name: userName(s, project.equipment_lead_id),
    conflicts: conflictsForLine(s, line),
    handovers: handoverViews(s, line.line_id),
    reservation: reservationView(s, line.line_id),
    return_declaration: returnDeclarationView(s, line.return_id),
    accessories: accessoriesOfLine(s, line),
    disruption: openDisruptionForLine(s, line.line_id),
  }
}

function buildGate(request: BorrowRequest, lines: BorrowLineView[]): BatchGate {
  const items: GateItem[] = []

  const unreviewed = lines.filter((line) => line.review_result !== 'passed')
  items.push({
    key: 'review',
    label: '本批核查完成',
    ok: unreviewed.length === 0,
    detail:
      unreviewed.length === 0
        ? '全部明细核查通过'
        : `还有 ${unreviewed.length} 件未完成核查：${unreviewed
            .map((line) => line.asset.asset_code)
            .join('、')}`,
  })

  const pendingConfirmations = lines.filter(
    (line) => line.lead_confirmation === 'pending' || line.lead_confirmation === 'rejected',
  )
  items.push({
    key: 'confirmation',
    label: '调配 / 增补已确认',
    ok: pendingConfirmations.length === 0,
    detail:
      pendingConfirmations.length === 0
        ? '无需负责人确认的变更'
        : `有 ${pendingConfirmations.length} 项调配等待负责人确认`,
  })

  const unavailable = lines.filter((line) => line.asset.physical_status !== 'available')
  const conflicted = lines.filter((line) => line.conflicts.length > 0)
  items.push({
    key: 'availability',
    label: '零重叠冲突',
    ok: unavailable.length === 0 && conflicted.length === 0,
    detail:
      unavailable.length > 0
        ? `${unavailable[0]?.asset.asset_code ?? ''} 当前为${
            unavailable[0] ? PHYSICAL_STATUS_LABELS[unavailable[0].asset.physical_status] : ''
          }，暂不可借用`
        : conflicted.length > 0
          ? `${conflicted.length} 件设备档期冲突：${conflicted
              .map((line) => line.asset.asset_code)
              .join('、')}`
          : '全部实例可使用且档期不重叠',
  })

  items.push({
    key: 'version',
    label: '版本一致',
    ok: true,
    detail: `提交时比对清单版本 v${request.version}`,
  })

  return { ok: items.every((item) => item.ok), version: request.version, items }
}

function buildBatch(s: SeedData, request: BorrowRequest): Batch {
  const lines = s.borrow_lines
    .filter((line) => line.request_id === request.request_id)
    .map((line) => lineView(s, line))
  // A line cancelled before approval is out of the batch: it must not keep the
  // review gate open, and its device must not block availability.
  const active = lines.filter((line) => line.line_status !== 'cancelled')
  return {
    request,
    lines,
    review_done: active.filter((line) => line.review_result === 'passed').length,
    review_total: active.length,
    conflict_count: active.reduce((total, line) => total + line.conflicts.length, 0),
    gate: buildGate(request, active),
  }
}

function sortBatches(batches: Batch[]): Batch[] {
  return [...batches].sort((a, b) => {
    const byStatus = REQUEST_ORDER[a.request.request_status] - REQUEST_ORDER[b.request.request_status]
    if (byStatus !== 0) return byStatus
    return (b.request.submitted_at ?? '').localeCompare(a.request.submitted_at ?? '')
  })
}

// Pending approval no longer blocks another project: concurrent requests may wait for
// the same device and the approval-time instance lock decides the winner (ADR-SDD-01).
const OCCUPYING_REQUEST_STATUSES: ReadonlyArray<RequestStatus> = ['approved', 'in_progress']

const OCCUPYING_LINE_STATUSES: ReadonlyArray<BorrowLine['line_status']> = [
  'pending_review',
  'awaiting_confirmation',
  'ready_for_checkout',
  'checked_out',
  'awaiting_inspection',
]

interface SelectionConflict {
  instance_id: string
  asset_code: string
  project_name: string
  start_date: string
  end_date: string
  source: 'reservation' | 'request'
}

function isValidIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const [year, month, day] = value.split('-').map(Number)
  if (!year || !month || !day) return false
  const parsed = new Date(Date.UTC(year, month - 1, day))
  return (
    parsed.getUTCFullYear() === year &&
    parsed.getUTCMonth() === month - 1 &&
    parsed.getUTCDate() === day
  )
}

/**
 * Closed-interval conflict sweep across the whole project set (P7 submit gate).
 * A candidate is blocked by any live reservation or any active line of another
 * approved/in-progress request whose inclusive [start, end] intersects the
 * candidate interval. Pending approval is intentionally not occupying.
 */
function selectionConflicts(
  s: SeedData,
  instanceIds: string[],
  start: string,
  end: string,
  excludeRequestId: string | null,
): SelectionConflict[] {
  const selected = new Set(instanceIds)
  const seen = new Set<string>()
  const hits: SelectionConflict[] = []

  function push(conflict: SelectionConflict): void {
    const key =
      conflict.instance_id +
      ':' +
      conflict.project_name +
      ':' +
      conflict.start_date +
      ':' +
      conflict.end_date
    if (seen.has(key)) return
    seen.add(key)
    hits.push(conflict)
  }

  function assetCode(instanceId: string): string {
    return s.equipment_instances.find((item) => item.instance_id === instanceId)?.asset_code ?? instanceId
  }

  function projectNameOfRequest(requestId: string): string {
    const request = s.borrow_requests.find((item) => item.request_id === requestId)
    if (!request) return '未知项目'
    return s.projects.find((item) => item.project_id === request.project_id)?.name ?? '未知项目'
  }

  for (const reservation of s.reservations) {
    if (reservation.reservation_status === 'released') continue
    if (!selected.has(reservation.instance_id)) continue
    if (!overlaps(start, end, reservation.start_date, reservation.end_date)) continue
    const line = s.borrow_lines.find((item) => item.line_id === reservation.line_id)
    if (!line || line.request_id === excludeRequestId) continue
    push({
      instance_id: reservation.instance_id,
      asset_code: assetCode(reservation.instance_id),
      project_name: projectNameOfRequest(line.request_id),
      start_date: reservation.start_date,
      end_date: reservation.end_date,
      source: 'reservation',
    })
  }

  for (const request of s.borrow_requests) {
    if (request.request_id === excludeRequestId) continue
    if (!OCCUPYING_REQUEST_STATUSES.includes(request.request_status)) continue
    for (const line of s.borrow_lines) {
      if (line.request_id !== request.request_id) continue
      if (!selected.has(line.instance_id)) continue
      if (!OCCUPYING_LINE_STATUSES.includes(line.line_status)) continue
      if (!overlaps(start, end, line.planned_start, line.planned_end)) continue
      // A live reservation already reported this occupation; do not double-count it.
      if (
        s.reservations.some(
          (item) => item.line_id === line.line_id && item.reservation_status !== 'released',
        )
      ) {
        continue
      }
      push({
        instance_id: line.instance_id,
        asset_code: assetCode(line.instance_id),
        project_name: projectNameOfRequest(request.request_id),
        start_date: line.planned_start,
        end_date: line.planned_end,
        source: 'request',
      })
    }
  }

  return hits
}

function nextAction(s: SeedData, project: Project): string {
  switch (project.project_status) {
    case 'draft':
      return '继续填报清单并提交申请'
    case 'pending_approval':
      return '等待设备库管理员审批'
    case 'rejected':
      return '在「申请」分区重开原单后重新提交审批'
    case 'archived':
      return '项目已归档，只读'
    case 'completed':
      return '等待设备库管理员在归还验收页完成归档'
    case 'active': {
      const requests = s.borrow_requests.filter((item) => item.project_id === project.project_id)
      const lines = s.borrow_lines.filter((line) =>
        requests.some((request) => request.request_id === line.request_id),
      )
      if (lines.some((line) => line.line_status === 'awaiting_inspection')) {
        return '前往归还验收页完成归还验收'
      }
      if (lines.some((line) => line.line_status === 'ready_for_checkout')) {
        return '前往交接台确认出库交接'
      }
      if (lines.length > 0 && lines.every((line) => TERMINAL_LINE_STATUSES.includes(line.line_status))) {
        return '设备已全部归还，可标记拍摄完毕'
      }
      return '拍摄执行中，按单件归还'
    }
    default:
      return '—'
  }
}

function appendAudit(
  s: SeedData,
  actorId: string,
  action: AuditAction,
  targetType: string,
  targetId: string,
  note: string,
): void {
  s.audit_entries.push({
    audit_id: nextId(
      'AUDT',
      s.audit_entries.map((item) => item.audit_id),
    ),
    actor_id: actorId,
    action,
    target_type: targetType,
    target_id: targetId,
    occurred_at: demoNow(),
    note,
  })
}

function releaseReservation(s: SeedData, lineId: string): void {
  for (const reservation of s.reservations) {
    if (reservation.line_id === lineId && reservation.reservation_status !== 'released') {
      reservation.reservation_status = 'released'
    }
  }
}

function maybeCompleteRequest(s: SeedData, request: BorrowRequest): void {
  const lines = s.borrow_lines.filter((line) => line.request_id === request.request_id)
  if (lines.length === 0) return
  if (!lines.every((line) => TERMINAL_LINE_STATUSES.includes(line.line_status))) return
  const allCancelled = lines.every((line) => line.line_status === 'cancelled')
  request.request_status = allCancelled ? 'cancelled' : 'completed'
}

/* ------------------------------------------------------------------ *
 * Auth
 * ------------------------------------------------------------------ */

export async function login(accountId: string, _password?: string): Promise<User> {
  await sleep()
  const s = store()
  const needle = accountId.trim().toLowerCase()
  const user = s.users.find(
    (item) => item.user_id.toLowerCase() === needle || item.account.toLowerCase() === needle,
  )
  if (!user) throw new ApiError('AUTH_INVALID_ACCOUNT', '账号或密码不正确')
  if (!user.enabled) throw new ApiError('AUTH_ACCOUNT_DISABLED', '账号已停用，请联系系统管理员')
  user.last_login_at = demoNow()
  return { ...user }
}

export async function logout(): Promise<void> {
  await sleep()
}

export async function getMe(): Promise<User> {
  return read(() => ({ ...actor() }))
}

export async function getCsrf(): Promise<void> {
  await sleep(20)
}

/** Extension: P0 demo picker and P10 account list; no business mutation. */
export async function listAccounts(): Promise<User[]> {
  return read(() => [...store().users])
}

/* ------------------------------------------------------------------ *
 * Projects / requests
 * ------------------------------------------------------------------ */

export async function listProjects(filter: ProjectFilter = {}): Promise<Project[]> {
  return read(() => {
    const user = actor()
    const s = store()
    const role = filter.role ?? 'all'
    const includeArchived = filter.include_archived ?? true
    return s.projects
      .filter((project) => {
        if (!includeArchived && project.project_status === 'archived') return false
        if (filter.status && !filter.status.includes(project.project_status)) return false
        if (role === 'all') return true
        const member = s.project_members.find(
          (item) => item.project_id === project.project_id && item.user_id === user.user_id,
        )
        if (role === 'lead') return project.equipment_lead_id === user.user_id
        return Boolean(member) && project.equipment_lead_id !== user.user_id
      })
      .sort((a, b) => a.project_code.localeCompare(b.project_code))
  })
}

export async function getProject(id: string): Promise<ProjectDetail> {
  return read(() => {
    const user = actor()
    const s = store()
    const project = requireProjectAccess(s, id, user)
    const members: ProjectMemberView[] = s.project_members
      .filter((item) => item.project_id === id)
      .map((item) => {
        const memberUser = s.users.find((candidate) => candidate.user_id === item.user_id)
        return {
          ...item,
          display_name: memberUser?.display_name ?? '未知账号',
          system_role: memberUser?.system_role ?? 'member',
        }
      })
    const batches = sortBatches(
      s.borrow_requests
        .filter((request) => request.project_id === id)
        .map((request) => buildBatch(s, request)),
    )
    const pendingConfirmations = s.borrow_lines.filter(
      (line) =>
        line.lead_confirmation === 'pending' &&
        s.borrow_requests.some(
          (request) => request.request_id === line.request_id && request.project_id === id,
        ),
    ).length
    return {
      project,
      members,
      batches,
      pending_confirmations: pendingConfirmations,
      next_action: nextAction(s, project),
    }
  })
}

export async function listBatches(projectId: string): Promise<Batch[]> {
  return read(() => {
    const user = actor()
    const s = store()
    requireProjectAccess(s, projectId, user)
    return sortBatches(
      s.borrow_requests
        .filter((request) => request.project_id === projectId)
        .map((request) => buildBatch(s, request)),
    )
  })
}

/**
 * P7 submit command (extension, backward compatible).
 *
 * Submits an existing draft request (REQ-0005 for PRJ-0003) after writing the
 * project facts, the selected instances and the dates. It sweeps every project
 * for closed-interval conflicts and validates each instance's physical status,
 * then moves request + project to pending_approval and appends an audit entry.
 * No reservation is created here: only approveBatch() writes valid reservations.
 */
export async function submitProjectApplication(
  input: SubmitProjectApplicationInput,
): Promise<SubmitProjectApplicationResult> {
  return write(() => {
    const user = actor()
    const s = store()
    const project = findProject(s, input.project_id)
    requireProjectLead(project, user)
    if (project.project_status !== 'draft') {
      throw new ApiError(
        'PROJECT_STATE_INVALID',
        '项目当前为「' + PROJECT_STATUS_LABELS[project.project_status] + '」，只有草稿项目可以提交',
      )
    }

    const name = input.name.trim()
    if (name.length < 2 || name.length > 40) {
      throw new ApiError('FORM_INVALID', '项目名需为 2–40 个字')
    }
    const today = currentDemoDate()
    if (!isValidIsoDate(input.planned_start) || !isValidIsoDate(input.planned_end)) {
      throw new ApiError('FORM_INVALID', '档期格式必须为 YYYY-MM-DD')
    }
    if (input.planned_start < today) {
      throw new ApiError('FORM_INVALID', '开始日期不能早于今天（' + today + '）')
    }
    if (input.planned_end < input.planned_start) {
      throw new ApiError('FORM_INVALID', '结束日期不能早于开始日期')
    }

    if (input.instance_ids.length === 0) {
      throw new ApiError('GATE_EMPTY', '至少选择一件设备才能提交')
    }
    if (new Set(input.instance_ids).size !== input.instance_ids.length) {
      throw new ApiError('FORM_INVALID', '同一实例不能重复选择')
    }
    for (const instanceId of input.instance_ids) {
      const instance = findInstance(s, instanceId)
      if (instance.physical_status !== 'available') {
        throw new ApiError(
          'GATE_AVAILABILITY',
          instance.asset_code +
            ' 当前为「' +
            PHYSICAL_STATUS_LABELS[instance.physical_status] +
            '」，暂不可借用',
        )
      }
    }

    let request: BorrowRequest | null = null
    if (input.request_id) {
      request = findRequest(s, input.request_id)
      if (request.project_id !== project.project_id) {
        throw new ApiError('FORM_INVALID', '申请不属于该项目')
      }
      if (request.request_status !== 'draft') {
        throw new ApiError('BATCH_STATE_INVALID', '只有草稿申请可以提交')
      }
    } else {
      request =
        s.borrow_requests.find(
          (item) =>
            item.project_id === project.project_id && item.request_status === 'draft',
        ) ?? null
    }

    const conflicts = selectionConflicts(
      s,
      input.instance_ids,
      input.planned_start,
      input.planned_end,
      request?.request_id ?? null,
    )
    if (conflicts.length > 0) {
      const detail = conflicts
        .slice(0, 4)
        .map(
          (hit) =>
            hit.asset_code +
            '（' +
            hit.project_name +
            ' ' +
            hit.start_date +
            ' 至 ' +
            hit.end_date +
            '）',
        )
        .join('、')
      throw new ApiError(
        'GATE_CONFLICT',
        '有 ' + conflicts.length + ' 件设备档期冲突：' + detail + '；请更换实例或调整档期',
      )
    }

    if (!request) {
      request = {
        request_id: nextId(
          'REQ',
          s.borrow_requests.map((item) => item.request_id),
        ),
        project_id: project.project_id,
        request_type: 'initial',
        request_status: 'draft',
        submitted_by: user.user_id,
        submitted_at: null,
        approved_by: null,
        decided_at: null,
        reject_reason: null,
        version: 1,
        note: '由项目设备负责人在立项填报中提交',
      }
      s.borrow_requests.push(request)
    }

    const target = request
    for (const oldLine of s.borrow_lines.filter(
      (line) => line.request_id === target.request_id,
    )) {
      releaseReservation(s, oldLine.line_id)
    }

    let maxLine = 0
    for (const line of s.borrow_lines) {
      const match = /(\d+)$/.exec(line.line_id)
      if (match && match[1]) maxLine = Math.max(maxLine, Number(match[1]))
    }
    for (let index = s.borrow_lines.length - 1; index >= 0; index -= 1) {
      const line = s.borrow_lines[index]
      if (line && line.request_id === target.request_id) s.borrow_lines.splice(index, 1)
    }

    const createdAt = demoNow()
    const lineIds: string[] = []
    input.instance_ids.forEach((instanceId, index) => {
      const lineId = 'LINE-' + String(maxLine + 1 + index).padStart(4, '0')
      const line: BorrowLine = {
        line_id: lineId,
        request_id: target.request_id,
        instance_id: instanceId,
        planned_start: input.planned_start,
        planned_end: input.planned_end,
        line_status: 'pending_review',
        review_result: 'unreviewed',
        lead_confirmation: 'not_applicable',
        revision: 1,
        previous_instance_id: null,
        previous_planned_start: null,
        previous_planned_end: null,
        change_reason: null,
        return_id: null,
        created_at: createdAt,
      }
      s.borrow_lines.push(line)
      lineIds.push(lineId)
    })

    project.name = name
    project.planned_start = input.planned_start
    project.planned_end = input.planned_end
    project.description = input.description.trim()

    const participantIds = (input.member_ids ?? []).filter(
      (memberId) => memberId !== project.equipment_lead_id,
    )
    s.project_members = s.project_members.filter(
      (member) =>
        member.project_id !== project.project_id || member.member_role === 'lead',
    )
    for (const memberId of participantIds) {
      if (!s.users.some((item) => item.user_id === memberId && item.enabled)) continue
      s.project_members.push({
        project_id: project.project_id,
        user_id: memberId,
        member_role: 'participant',
      })
    }

    target.request_status = 'pending_approval'
    target.submitted_by = user.user_id
    target.submitted_at = createdAt
    target.approved_by = null
    target.decided_at = null
    target.reject_reason = null
    target.version += 1
    if (input.application_note?.trim()) target.note = input.application_note.trim()

    project.project_status = 'pending_approval'

    appendAudit(
      s,
      user.user_id,
      'submit',
      'request',
      target.request_id,
      '提交立项：' +
        input.instance_ids.length +
        ' 件，档期 ' +
        input.planned_start +
        ' 至 ' +
        input.planned_end,
    )

    return {
      project_id: project.project_id,
      request_id: target.request_id,
      line_ids: lineIds,
      version: target.version,
      status: 'pending_approval',
    }
  })
}

function validateLineSelection(
  s: SeedData,
  instanceIds: string[],
  start: string,
  end: string,
  excludeRequestId: string | null,
): void {
  const today = currentDemoDate()
  if (!isValidIsoDate(start) || !isValidIsoDate(end)) {
    throw new ApiError('FORM_INVALID', '档期格式必须为 YYYY-MM-DD')
  }
  if (start < today) {
    throw new ApiError('FORM_INVALID', `开始日期不能早于今天（${today}）`)
  }
  if (end < start) {
    throw new ApiError('FORM_INVALID', '结束日期不能早于开始日期')
  }
  if (instanceIds.length === 0) {
    throw new ApiError('GATE_EMPTY', '至少选择一件设备才能提交')
  }
  if (new Set(instanceIds).size !== instanceIds.length) {
    throw new ApiError('FORM_INVALID', '同一实例不能重复选择')
  }
  for (const instanceId of instanceIds) {
    const instance = findInstance(s, instanceId)
    if (instance.physical_status !== 'available') {
      throw new ApiError(
        'GATE_AVAILABILITY',
        `${instance.asset_code} 当前为「${PHYSICAL_STATUS_LABELS[instance.physical_status]}」，暂不可借用`,
      )
    }
  }
  const conflicts = selectionConflicts(s, instanceIds, start, end, excludeRequestId)
  if (conflicts.length > 0) {
    const detail = conflicts
      .slice(0, 4)
      .map((hit) => `${hit.asset_code}（${hit.project_name} ${hit.start_date} 至 ${hit.end_date}）`)
      .join('、')
    throw new ApiError(
      'GATE_CONFLICT',
      `有 ${conflicts.length} 件设备档期冲突：${detail}；请更换实例或调整档期`,
    )
  }
}

/** Create a brand-new draft project + empty initial draft request (CR-11 / CR-16). */
export async function createProject(input: CreateProjectInput): Promise<Project> {
  return write(() => {
    const user = actor()
    const s = store()
    if (user.system_role === 'system_admin') {
      throw new ApiError('FORBIDDEN', '系统管理员仅管理账号与角色，不能创建项目或担任负责人')
    }
    const name = input.name.trim()
    if (name.length < 2 || name.length > 40) {
      throw new ApiError('FORM_INVALID', '项目名需为 2–40 个字')
    }
    const today = currentDemoDate()
    if (!isValidIsoDate(input.planned_start) || !isValidIsoDate(input.planned_end)) {
      throw new ApiError('FORM_INVALID', '档期格式必须为 YYYY-MM-DD')
    }
    if (input.planned_start < today) {
      throw new ApiError('FORM_INVALID', `开始日期不能早于今天（${today}）`)
    }
    if (input.planned_end < input.planned_start) {
      throw new ApiError('FORM_INVALID', '结束日期不能早于开始日期')
    }

    const leadId = input.equipment_lead_id?.trim() || user.user_id
    const leadUser = s.users.find((item) => item.user_id === leadId && item.enabled)
    if (!leadUser) {
      throw new ApiError('NOT_FOUND', '指定的设备负责人不存在或已停用')
    }
    if (leadUser.system_role === 'system_admin') {
      throw new ApiError('FORBIDDEN', '系统管理员不能担任项目设备负责人')
    }

    const projectCode = nextId(
      'PRJ',
      s.projects.map((item) => item.project_code),
    )
    const createdAt = demoNow()
    const project: Project = {
      project_id: projectCode,
      project_code: projectCode,
      name,
      creator_id: user.user_id,
      equipment_lead_id: leadUser.user_id,
      planned_start: input.planned_start,
      planned_end: input.planned_end,
      project_status: 'draft',
      description: input.description.trim(),
      created_at: createdAt,
    }
    s.projects.push(project)
    s.project_members.push({
      project_id: project.project_id,
      user_id: leadUser.user_id,
      member_role: 'lead',
    })
    for (const memberId of new Set(input.member_ids ?? [])) {
      if (memberId === leadUser.user_id) continue
      if (!s.users.some((item) => item.user_id === memberId && item.enabled)) continue
      s.project_members.push({
        project_id: project.project_id,
        user_id: memberId,
        member_role: 'participant',
      })
    }

    const requestId = nextId(
      'REQ',
      s.borrow_requests.map((item) => item.request_id),
    )
    s.borrow_requests.push({
      request_id: requestId,
      project_id: project.project_id,
      request_type: 'initial',
      request_status: 'draft',
      submitted_by: leadUser.user_id,
      submitted_at: null,
      approved_by: null,
      decided_at: null,
      reject_reason: null,
      version: 1,
      note: '新建项目初始清单草稿',
    })
    appendAudit(s, user.user_id, 'create_project', 'project', project.project_id, `创建项目 ${projectCode}`)
    return { ...project }
  })
}

/** Submit a supplement borrow request on an active project (CR-02 / BR-30). */
export async function submitSupplementRequest(
  input: SubmitSupplementInput,
): Promise<SubmitProjectApplicationResult> {
  return write(() => {
    const user = actor()
    const s = store()
    const project = findProject(s, input.project_id)
    requireProjectLead(project, user)
    if (project.project_status !== 'active') {
      throw new ApiError(
        'PROJECT_STATE_INVALID',
        `项目当前为「${PROJECT_STATUS_LABELS[project.project_status]}」，只有活跃项目可以提交追加申请`,
      )
    }
    const existingPending = s.borrow_requests.find(
      (item) => item.project_id === project.project_id && item.request_status === 'pending_approval',
    )
    if (existingPending) {
      throw new ApiError(
        'GATE_PENDING_REQUEST',
        `本项目已有待审批申请 ${existingPending.request_id}，请等待审批完成后再追加`,
      )
    }
    validateLineSelection(s, input.instance_ids, input.planned_start, input.planned_end, null)

    const requestId = nextId(
      'REQ',
      s.borrow_requests.map((item) => item.request_id),
    )
    const createdAt = demoNow()
    const request: BorrowRequest = {
      request_id: requestId,
      project_id: project.project_id,
      request_type: 'supplement',
      request_status: 'pending_approval',
      submitted_by: user.user_id,
      submitted_at: createdAt,
      approved_by: null,
      decided_at: null,
      reject_reason: null,
      version: 1,
      note: input.application_note?.trim() || '项目追加借用申请',
    }
    s.borrow_requests.push(request)

    let maxLine = 0
    for (const line of s.borrow_lines) {
      const match = /(\d+)$/.exec(line.line_id)
      if (match && match[1]) maxLine = Math.max(maxLine, Number(match[1]))
    }
    const lineIds: string[] = []
    input.instance_ids.forEach((instanceId, index) => {
      const lineId = 'LINE-' + String(maxLine + 1 + index).padStart(4, '0')
      s.borrow_lines.push({
        line_id: lineId,
        request_id: requestId,
        instance_id: instanceId,
        planned_start: input.planned_start,
        planned_end: input.planned_end,
        line_status: 'pending_review',
        review_result: 'unreviewed',
        lead_confirmation: 'not_applicable',
        revision: 1,
        previous_instance_id: null,
        previous_planned_start: null,
        previous_planned_end: null,
        change_reason: null,
        return_id: null,
        created_at: createdAt,
      })
      lineIds.push(lineId)
    })

    appendAudit(
      s,
      user.user_id,
      'submit_supplement',
      'request',
      requestId,
      `提交追加申请：${input.instance_ids.length} 件，档期 ${input.planned_start} 至 ${input.planned_end}`,
    )

    return {
      project_id: project.project_id,
      request_id: requestId,
      line_ids: lineIds,
      version: request.version,
      status: 'pending_approval',
    }
  })
}

/** CR-05 / BR-29: edit a pending_approval request (initial or supplement) before final decision. */
export async function updatePendingRequest(
  requestId: string,
  input: UpdatePendingRequestInput,
): Promise<Batch> {
  return write(() => {
    const user = actor()
    const s = store()
    const request = findRequest(s, requestId)
    const project = findProject(s, request.project_id)
    requireProjectLead(project, user)
    if (project.project_status === 'archived') {
      throw new ApiError('PROJECT_STATE_INVALID', '项目已归档，不能修改申请')
    }
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批状态的申请可以直接修改清单', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (request.version !== input.expected_version) {
      throw new ApiError('CONFLICT_VERSION', '申请版本已变化，请刷新后再编辑', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }

    const oldActiveLines = s.borrow_lines.filter(
      (line) => line.request_id === requestId && line.line_status !== 'cancelled',
    )
    const fallbackStart = oldActiveLines[0]?.planned_start ?? project.planned_start
    const fallbackEnd = oldActiveLines[0]?.planned_end ?? project.planned_end
    const nextStart = input.planned_start ?? fallbackStart
    const nextEnd = input.planned_end ?? fallbackEnd

    validateLineSelection(s, input.instance_ids, nextStart, nextEnd, request.request_id)

    const oldByInstance = new Map<string, BorrowLine>()
    for (const oldLine of oldActiveLines) {
      if (!oldByInstance.has(oldLine.instance_id)) {
        oldByInstance.set(oldLine.instance_id, oldLine)
      }
    }

    // Clear stale pending inbox confirmations for lines being replaced or modified.
    const oldLineIds = new Set(oldActiveLines.map((item) => item.line_id))
    for (const item of s.inbox_items) {
      if (item.line_id && oldLineIds.has(item.line_id) && item.status === 'pending') {
        item.status = 'handled'
      }
    }

    // Compute maxLine BEFORE removing active lines so newly allocated IDs never collide or reuse deleted IDs.
    let maxLine = 0
    for (const line of s.borrow_lines) {
      const match = /(\d+)$/.exec(line.line_id)
      if (match && match[1]) maxLine = Math.max(maxLine, Number(match[1]))
    }

    // Remove previous non-cancelled lines of this pending request and write updated set.
    for (let index = s.borrow_lines.length - 1; index >= 0; index -= 1) {
      const line = s.borrow_lines[index]
      if (line && line.request_id === requestId && line.line_status !== 'cancelled') {
        s.borrow_lines.splice(index, 1)
      }
    }

    const now = demoNow()
    input.instance_ids.forEach((instanceId, index) => {
      const prev = oldByInstance.get(instanceId)
      const unchanged =
        prev &&
        prev.planned_start === nextStart &&
        prev.planned_end === nextEnd &&
        prev.line_status !== 'awaiting_confirmation'
      if (unchanged && prev) {
        s.borrow_lines.push({ ...prev })
      } else {
        const lineId = 'LINE-' + String(maxLine + 1 + index).padStart(4, '0')
        s.borrow_lines.push({
          line_id: lineId,
          request_id: requestId,
          instance_id: instanceId,
          planned_start: nextStart,
          planned_end: nextEnd,
          line_status: 'pending_review',
          review_result: 'unreviewed',
          lead_confirmation: 'not_applicable',
          revision: (prev?.revision ?? 0) + 1,
          previous_instance_id: null,
          previous_planned_start: null,
          previous_planned_end: null,
          change_reason: null,
          return_id: null,
          created_at: now,
        })
      }
    })

    if (request.request_type === 'initial') {
      project.planned_start = nextStart
      project.planned_end = nextEnd
    }
    if (input.application_note?.trim()) request.note = input.application_note.trim()
    request.version += 1

    appendAudit(
      s,
      user.user_id,
      'update_pending_request',
      'request',
      requestId,
      `终审前修改清单（v${request.version}，共 ${input.instance_ids.length} 件）`,
    )
    return buildBatch(s, request)
  })
}

export async function recordReview(lineId: string, expectedRevision?: number): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const line = findLine(s, lineId)
    const request = findRequest(s, line.request_id)
    const project = findProject(s, request.project_id)
    requireNonLeadManager(project, user)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批批次可以核查', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (expectedRevision !== undefined && line.revision !== expectedRevision) {
      throw new ApiError('CONFLICT_VERSION', '该明细已被修改，请刷新最新核查状态后再试', {
        currentVersion: line.revision,
        latestState: lineView(s, line),
      })
    }
    if (line.line_status === 'awaiting_confirmation') {
      throw new ApiError('GATE_CONFIRMATION_PENDING', '该明细等待负责人确认，暂不能核查')
    }
    if (line.review_result === 'passed') {
      throw new ApiError('LINE_STATE_INVALID', '该明细已核查通过')
    }
    line.review_result = 'passed'
    appendAudit(
      s,
      user.user_id,
      'record_review',
      'line',
      line.line_id,
      `${findInstance(s, line.instance_id).asset_code} 核查通过`,
    )
  })
}

/** Extension: P3 「取消核查」; only the review flag is reset. */
export async function clearReview(lineId: string, expectedRevision?: number): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const line = findLine(s, lineId)
    const request = findRequest(s, line.request_id)
    const project = findProject(s, request.project_id)
    requireNonLeadManager(project, user)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批批次可以取消核查', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (expectedRevision !== undefined && line.revision !== expectedRevision) {
      throw new ApiError('CONFLICT_VERSION', '该明细已被修改，请刷新后再试', {
        currentVersion: line.revision,
        latestState: lineView(s, line),
      })
    }
    line.review_result = 'unreviewed'
    appendAudit(
      s,
      user.user_id,
      'record_review',
      'line',
      line.line_id,
      `${findInstance(s, line.instance_id).asset_code} 取消核查`,
    )
  })
}

export async function batchReview(
  batchId: string,
  expectedVersion?: number,
): Promise<{ affected: number }> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const request = findRequest(s, batchId)
    const project = findProject(s, request.project_id)
    requireNonLeadManager(project, user)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批批次可以批量核查', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (expectedVersion !== undefined && request.version !== expectedVersion) {
      throw new ApiError('CONFLICT_VERSION', '清单版本已变化，请刷新后再批量核查', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    const targets = s.borrow_lines.filter(
      (line) =>
        line.request_id === batchId &&
        line.line_status !== 'cancelled' &&
        line.review_result === 'unreviewed' &&
        (line.lead_confirmation === 'not_applicable' || line.lead_confirmation === 'accepted'),
    )
    for (const line of targets) line.review_result = 'passed'
    appendAudit(
      s,
      user.user_id,
      'batch_review',
      'request',
      batchId,
      `一键核查 ${targets.length} 件（不产生批准、不生成预约）`,
    )
    return { affected: targets.length }
  })
}

export async function approveBatch(batchId: string, version: number): Promise<Batch> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const request = findRequest(s, batchId)
    const project = projectOfRequest(s, batchId)
    requireNonLeadManager(project, user)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError(
        'BATCH_STATE_INVALID',
        `该申请当前为「${REQUEST_STATUS_LABELS[request.request_status]}」，不能批准`,
        {
          currentVersion: request.version,
          latestState: buildBatch(s, request),
        },
      )
    }
    if (request.version !== version) {
      throw new ApiError('CONFLICT_VERSION', '清单已变更，请重新核查', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    const activeLines = s.borrow_lines.filter(
      (item) => item.request_id === batchId && item.line_status !== 'cancelled',
    )
    if (activeLines.length === 0) {
      throw new ApiError('GATE_EMPTY', '该批次有效明细已全部取消，不能批准')
    }
    const batch = buildBatch(s, request)
    const blocking = batch.gate.items.find((item) => !item.ok)
    if (blocking) {
      const code =
        blocking.key === 'review'
          ? 'GATE_REVIEW_INCOMPLETE'
          : blocking.key === 'confirmation'
            ? 'GATE_CONFIRMATION_PENDING'
            : 'GATE_AVAILABILITY'
      throw new ApiError(code, blocking.detail)
    }

    request.request_status = 'approved'
    request.approved_by = user.user_id
    request.decided_at = demoNow()
    request.version += 1
    for (const line of activeLines) {
      line.line_status = 'ready_for_checkout'
      if (!s.reservations.some((item) => item.line_id === line.line_id)) {
        s.reservations.push({
          reservation_id: nextId(
            'RES',
            s.reservations.map((item) => item.reservation_id),
          ),
          line_id: line.line_id,
          instance_id: line.instance_id,
          start_date: line.planned_start,
          end_date: line.planned_end,
          reservation_status: 'valid',
        })
      }
    }
    if (request.request_type === 'initial') {
      project.project_status = 'active'
    }
    appendAudit(
      s,
      user.user_id,
      'approve',
      'request',
      request.request_id,
      '整单批准，写入有效预约',
    )
    return buildBatch(s, request)
  })
}

export async function rejectBatch(
  batchId: string,
  reason: string,
  expectedVersion?: number,
): Promise<Batch> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const request = findRequest(s, batchId)
    const project = findProject(s, request.project_id)
    requireNonLeadManager(project, user)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批批次可以驳回', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (expectedVersion !== undefined && request.version !== expectedVersion) {
      throw new ApiError('CONFLICT_VERSION', '清单版本已变化，请刷新后再驳回', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (!reason.trim()) {
      throw new ApiError('REASON_REQUIRED', '驳回必须填写理由')
    }
    request.request_status = 'rejected'
    request.reject_reason = reason.trim()
    request.decided_at = demoNow()
    request.version += 1
    if (request.request_type === 'initial') {
      project.project_status = 'rejected'
    }
    const lineIds = new Set<string>()
    for (const line of s.borrow_lines.filter(
      (item) => item.request_id === batchId && item.line_status !== 'cancelled',
    )) {
      line.line_status = 'rejected'
      lineIds.add(line.line_id)
    }
    for (const item of s.inbox_items) {
      if (
        item.line_id &&
        lineIds.has(item.line_id) &&
        item.kind === 'change_confirmation' &&
        item.status === 'pending'
      ) {
        item.status = 'handled'
      }
    }
    appendAudit(s, user.user_id, 'reject', 'request', request.request_id, reason.trim())
    return buildBatch(s, request)
  })
}

export async function requestChange(
  lineId: string,
  newInstanceId: string,
  expectedRevision?: number,
  reason?: string,
): Promise<BorrowLineView> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const line = findLine(s, lineId)
    const request = findRequest(s, line.request_id)
    const project = projectOfRequest(s, line.request_id)
    requireNonLeadManager(project, user)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批批次可以调配实例', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (expectedRevision !== undefined && line.revision !== expectedRevision) {
      throw new ApiError('CONFLICT_VERSION', '该明细已被修改，请刷新后再调配', {
        currentVersion: line.revision,
        latestState: lineView(s, line),
      })
    }
    if (line.instance_id === newInstanceId) {
      throw new ApiError('LINE_STATE_INVALID', '新实例与当前实例相同')
    }
    const fromInstance = findInstance(s, line.instance_id)
    const instance = findInstance(s, newInstanceId)
    if (instance.physical_status !== 'available') {
      throw new ApiError(
        'GATE_AVAILABILITY',
        `${instance.asset_code} 当前为「${PHYSICAL_STATUS_LABELS[instance.physical_status]}」，暂不可借用`,
      )
    }
    const fromId = line.instance_id
    const fromCode = fromInstance.asset_code
    const nextCode = instance.asset_code
    line.previous_instance_id = fromId
    line.instance_id = newInstanceId
    line.revision += 1
    line.review_result = 'unreviewed'
    line.lead_confirmation = 'pending'
    line.line_status = 'awaiting_confirmation'
    line.change_reason = reason?.trim() || `原 ${fromCode} 不可用，管理员调配 ${nextCode}`
    request.version += 1

    const existing = s.inbox_items.find(
      (item) => item.line_id === line.line_id && item.status === 'pending',
    )
    if (existing) {
      existing.asset_code = nextCode
      existing.summary = `${nextCode} 调配待你确认`
      existing.detail = `原 ${fromCode} 调配为 ${nextCode}，档期 ${line.planned_start} 至 ${line.planned_end}。`
      existing.created_at = demoNow()
    } else {
      s.inbox_items.push({
        inbox_id: nextId(
          'INB',
          s.inbox_items.map((item) => item.inbox_id),
        ),
        kind: 'change_confirmation',
        project_id: project.project_id,
        project_name: project.name,
        line_id: line.line_id,
        asset_code: nextCode,
        summary: `${nextCode} 调配待你确认`,
        detail: `原 ${fromCode} 调配为 ${nextCode}，档期 ${line.planned_start} 至 ${line.planned_end}。`,
        target_user_id: project.equipment_lead_id,
        status: 'pending',
        created_at: demoNow(),
      })
    }
    appendAudit(
      s,
      user.user_id,
      'propose_change',
      'line',
      line.line_id,
      `${fromCode} → ${nextCode}，等待负责人确认`,
    )
    return lineView(s, line)
  })
}

export async function confirmChange(
  confirmationId: string,
  decision: LeadDecision,
  expectedRevision?: number,
  note?: string,
): Promise<void> {
  return write(() => {
    const user = actor()
    const s = store()
    const directLine = s.borrow_lines.find((item) => item.line_id === confirmationId)
    const line =
      directLine ??
      (() => {
        const confirmation = s.lead_confirmations.find(
          (item) => item.confirmation_id === confirmationId,
        )
        if (!confirmation) throw new ApiError('NOT_FOUND', `确认事项 ${confirmationId} 不存在`)
        return findLine(s, confirmation.line_id)
      })()
    const request = findRequest(s, line.request_id)
    const project = projectOfRequest(s, line.request_id)
    requireProjectLead(project, user)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '该申请已不在待审批状态', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (expectedRevision !== undefined && line.revision !== expectedRevision) {
      throw new ApiError('CONFLICT_VERSION', '调配记录已变化，请刷新后再确认', {
        currentVersion: line.revision,
        latestState: lineView(s, line),
      })
    }
    if (line.lead_confirmation !== 'pending') {
      throw new ApiError('LINE_STATE_INVALID', '该变更已处理或无需确认')
    }
    const record: LeadConfirmation = {
      confirmation_id: nextId(
        'CONF',
        s.lead_confirmations.map((item) => item.confirmation_id),
      ),
      line_id: line.line_id,
      line_revision: line.revision,
      decision,
      confirmed_by: user.user_id,
      confirmed_at: demoNow(),
      note: note?.trim() || (decision === 'accepted' ? '负责人接受调配' : '负责人拒绝调配'),
    }
    s.lead_confirmations.push(record)
    line.lead_confirmation = decision
    line.line_status = 'pending_review'
    line.review_result = 'unreviewed'
    request.version += 1
    for (const item of s.inbox_items) {
      if (item.line_id === line.line_id && item.status === 'pending') item.status = 'handled'
    }
    appendAudit(
      s,
      user.user_id,
      'confirm_change',
      'line',
      line.line_id,
      decision === 'accepted' ? '负责人接受调配，核查失效' : '负责人拒绝调配，回待核查',
    )
  })
}

export async function cancelLine(lineId: string, expectedRevision?: number): Promise<void> {
  return write(() => {
    const user = actor()
    const s = store()
    const line = findLine(s, lineId)
    const request = findRequest(s, line.request_id)
    const project = projectOfRequest(s, line.request_id)
    if (user.system_role !== 'equipment_manager' && project.equipment_lead_id !== user.user_id) {
      throw new ApiError('FORBIDDEN', '仅设备库管理员或本项目负责人可以取消预约明细')
    }
    if (expectedRevision !== undefined && line.revision !== expectedRevision) {
      throw new ApiError('CONFLICT_VERSION', '该明细已被修改，请刷新后再试', {
        currentVersion: line.revision,
        latestState: lineView(s, line),
      })
    }
    if (line.line_status === 'checked_out' || line.line_status === 'awaiting_inspection') {
      throw new ApiError('LINE_STATE_INVALID', '已出库的设备不能取消，请走归还或遗失流程')
    }
    if (TERMINAL_LINE_STATUSES.includes(line.line_status)) {
      throw new ApiError('LINE_STATE_INVALID', '该明细已终结，不能取消')
    }
    if (request.request_status === 'draft') {
      throw new ApiError('BATCH_STATE_INVALID', '草稿清单请在立项填报页调整，这里不办理取消')
    }
    if (request.request_status === 'pending_approval') {
      request.version += 1
    }
    line.line_status = 'cancelled'
    releaseReservation(s, line.line_id)
    closeDisruptionOnCancel(s, line.line_id, user.user_id)
    for (const item of s.inbox_items) {
      if (
        item.line_id === line.line_id &&
        item.kind === 'change_confirmation' &&
        item.status === 'pending'
      ) {
        item.status = 'handled'
      }
    }
    maybeCompleteRequest(s, request)
    if (
      request.request_status === 'cancelled' &&
      request.request_type === 'initial' &&
      project.project_status === 'pending_approval'
    ) {
      project.project_status = 'draft'
    }
    appendAudit(s, user.user_id, 'cancel_line', 'line', line.line_id, '取消预约明细并释放占用')
  })
}

/**
 * Lead's single return entry: pick the devices and declare one location or photo.
 * Lines stay 已出库 until the warehouse receives them; there is no acceptance step,
 * and the declaration is what P9 groups by ("one location for N devices").
 */
export async function declareReturn(
  projectId: string,
  lineIds: string[],
  input: ReceiveInput = {},
): Promise<{ return_id: string; count: number; is_early: boolean }> {
  return write(() => {
    const user = actor()
    const s = store()
    const project = findProject(s, projectId)
    requireProjectLead(project, user)
    if (project.project_status === 'archived') {
      throw new ApiError('PROJECT_STATE_INVALID', '项目已归档，不能再归还设备')
    }
    if (lineIds.length === 0) throw new ApiError('LINE_STATE_INVALID', '请至少勾选一件设备')

    const evidenceIds = [...new Set(input.evidence_ids ?? [])]
    const location = input.location_description?.trim() || null
    if (evidenceIds.length === 0 && !location) {
      throw new ApiError('GATE_EVIDENCE_REQUIRED', '归还需一张总体照片或一个归还地点（二选一）')
    }
    for (const evidenceId of evidenceIds) {
      const evidence = findEvidence(s, evidenceId)
      if (evidence.upload_status !== 'uploaded') {
        throw new ApiError('GATE_EVIDENCE_REQUIRED', '照片还没有上传成功，请重新上传')
      }
    }

    const lines = lineIds.map((lineId) => findLine(s, lineId))
    for (const line of lines) {
      const owner = projectOfRequest(s, line.request_id)
      if (owner.project_id !== projectId) {
        throw new ApiError('LINE_STATE_INVALID', '只能归还本项目的设备')
      }
      if (line.line_status !== 'checked_out') {
        throw new ApiError(
          'LINE_STATE_INVALID',
          `${findInstance(s, line.instance_id).asset_code} 当前不是已出库状态`,
        )
      }
      if (line.return_id) {
        throw new ApiError('LINE_STATE_INVALID', '该设备已经提交过归还，等待库房签收')
      }
    }

    const submittedAt = demoNow()
    const isEarly = lines.some((line) => submittedAt.slice(0, 10) < line.planned_end)
    const returnId = nextId(
      'RET',
      s.return_declarations.map((item) => item.return_id),
    )
    s.return_declarations.push({
      return_id: returnId,
      project_id: projectId,
      submitted_by: user.user_id,
      submitted_at: submittedAt,
      location_description: location,
      evidence_ids: evidenceIds,
      line_ids: lines.map((line) => line.line_id),
      is_early: isEarly,
    })
    for (const line of lines) line.return_id = returnId
    appendAudit(
      s,
      user.user_id,
      'declare_return',
      'project',
      projectId,
      `申请归还 ${lines.length} 件${isEarly ? '（提前归还）' : ''}`,
    )
    return { return_id: returnId, count: lines.length, is_early: isEarly }
  })
}

/* ------------------------------------------------------------------ *
 * Handover / inspection
 * ------------------------------------------------------------------ */

export async function checkout(lineIds: string[], proof: CheckoutProof): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    if (lineIds.length === 0) throw new ApiError('LINE_STATE_INVALID', '请至少勾选一件设备')
    // evidence_ids is the current shape; evidence_id stays supported for older callers.
    const evidenceIds =
      proof.evidence_ids && proof.evidence_ids.length > 0
        ? [...new Set(proof.evidence_ids)]
        : proof.evidence_id
          ? [proof.evidence_id]
          : []
    const evidenceList = evidenceIds.map((id) => findEvidence(s, id))
    if (evidenceList.length === 0 && !proof.location_description?.trim()) {
      throw new ApiError('GATE_EVIDENCE_REQUIRED', '出库需总体照片或位置描述（二选一）')
    }
    for (const evidence of evidenceList) {
      if (evidence.upload_status !== 'uploaded') {
        throw new ApiError('GATE_EVIDENCE_REQUIRED', '照片尚未上传成功，请重新上传')
      }
    }

    const today = currentDemoDate()
    const lines = lineIds.map((lineId) => findLine(s, lineId))
    for (const line of lines) {
      const request = findRequest(s, line.request_id)
      const project = projectOfRequest(s, line.request_id)
      if (project.project_status !== 'active') {
        throw new ApiError(
          'PROJECT_STATE_INVALID',
          `项目当前为「${PROJECT_STATUS_LABELS[project.project_status]}」，不能出库`,
        )
      }
      if (request.request_status !== 'approved' && request.request_status !== 'in_progress') {
        throw new ApiError(
          'BATCH_STATE_INVALID',
          `申请当前为「${REQUEST_STATUS_LABELS[request.request_status]}」，不能出库`,
        )
      }
      if (line.line_status !== 'ready_for_checkout') {
        const code = findInstance(s, line.instance_id).asset_code
        throw new ApiError(
          'LINE_STATE_INVALID',
          `${code} 当前为「${LINE_STATUS_LABELS[line.line_status]}」，不能出库`,
        )
      }
      if (openDisruptionForLine(s, line.line_id)) {
        const code = findInstance(s, line.instance_id).asset_code
        throw new ApiError(
          'RESERVATION_DISRUPTED',
          `${code} 原预约处于受阻状态，需维修完成后复核放行或取消换机`,
        )
      }
      if (today < line.planned_start) {
        const code = findInstance(s, line.instance_id).asset_code
        throw new ApiError(
          'OUT_OF_BOOKING_WINDOW',
          `${code} 预约开始日为 ${line.planned_start}，未到取机日期，禁止提前出库`,
        )
      }
      if (today > line.planned_end) {
        const code = findInstance(s, line.instance_id).asset_code
        throw new ApiError(
          'OUT_OF_BOOKING_WINDOW',
          `${code} 已超过预约结束日 ${line.planned_end}，逾期不可出库，请取消后重新申请`,
        )
      }
      const instance = findInstance(s, line.instance_id)
      if (instance.physical_status !== 'available') {
        throw new ApiError(
          'GATE_AVAILABILITY',
          `${instance.asset_code} 当前为「${PHYSICAL_STATUS_LABELS[instance.physical_status]}」，请先处理异常`,
        )
      }
      const reservation = s.reservations.find(
        (item) => item.line_id === line.line_id && item.reservation_status === 'valid',
      )
      if (!reservation) {
        throw new ApiError('GATE_AVAILABILITY', `${instance.asset_code} 缺少有效预约`)
      }
    }

    const occurredAt = demoNow()
    const created: HandoverRecord[] = []
    const snapshotIds = s.handover_records.flatMap((record) =>
      (record.accessory_checks ?? []).map((check) => check.snapshot_id),
    )
    for (const line of lines) {
      const instance = findInstance(s, line.instance_id)
      const reservation = s.reservations.find((item) => item.line_id === line.line_id)
      line.line_status = 'checked_out'
      instance.physical_status = 'in_use'
      if (reservation) reservation.reservation_status = 'checked_out'
      const note = proof.line_notes?.[line.line_id]?.trim() || null
      const record: HandoverRecord = {
        record_id: nextId(
          'HND',
          s.handover_records.map((item) => item.record_id),
        ),
        line_id: line.line_id,
        kind: 'checkout',
        operator_id: user.user_id,
        occurred_at: occurredAt,
        location_description: proof.location_description?.trim() || null,
        evidence_id: evidenceList[0]?.evidence_id ?? null,
        evidence_ids: evidenceList.map((item) => item.evidence_id),
        note,
      }
      // Freeze the accessory list now: later ledger edits must not rewrite what went out.
      const accessoryChecks: AccessoryCheckSnapshot[] = s.accessory_items
        .filter((item) => item.instance_id === instance.instance_id)
        .map((item) => {
          const snapshotId = nextId('ACS', snapshotIds)
          snapshotIds.push(snapshotId)
          return {
            snapshot_id: snapshotId,
            line_id: line.line_id,
            accessory_id: item.accessory_id,
            name: item.name,
            unit: item.unit,
            expected_qty: item.expected_qty,
            actual_qty: item.expected_qty,
            note: '',
          }
        })
      if (accessoryChecks.length > 0) record.accessory_checks = accessoryChecks
      s.handover_records.push(record)
      created.push(record)
      const request = findRequest(s, line.request_id)
      if (request.request_status === 'approved') request.request_status = 'in_progress'
      appendAudit(
        s,
        user.user_id,
        'checkout',
        'line',
        line.line_id,
        note ? `确认出库交接（差异备注：${note}）` : '确认出库交接',
      )
    }
    // Every overall photo of the batch is bound to the handover anchor (first record).
    const anchor = created[0]
    if (anchor) {
      for (const evidence of evidenceList) {
        evidence.target_type = 'handover'
        evidence.target_id = anchor.record_id
      }
    }
  })
}

export async function receive(lineIds: string[], input: ReceiveInput = {}): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    if (lineIds.length === 0) throw new ApiError('LINE_STATE_INVALID', '请至少勾选一件设备')
    const evidenceIds = [...new Set(input.evidence_ids ?? [])]
    const locationDescription = input.location_description?.trim() || null
    for (const id of evidenceIds) {
      const evidence = findEvidence(s, id)
      if (evidence.upload_status !== 'uploaded') {
        throw new ApiError('GATE_EVIDENCE_REQUIRED', '照片还没有上传成功，请重新上传')
      }
    }

    const lines = lineIds.map((lineId) => findLine(s, lineId))
    // Validate all lines and evidence atomically before mutating any state.
    const prepared = lines.map((line) => {
      const instance = findInstance(s, line.instance_id)
      if (line.line_status !== 'checked_out') {
        throw new ApiError('LINE_STATE_INVALID', `${instance.asset_code} 当前不是已出库状态`)
      }
      const declaration = line.return_id
        ? s.return_declarations.find((item) => item.return_id === line.return_id)
        : null
      const lineLocation = locationDescription ?? declaration?.location_description ?? null
      const lineEvidence =
        evidenceIds.length > 0 ? evidenceIds : [...new Set(declaration?.evidence_ids ?? [])]
      if (!lineLocation && lineEvidence.length === 0) {
        throw new ApiError(
          'GATE_EVIDENCE_REQUIRED',
          `${instance.asset_code} 缺少归还地点或照片：签收前请补一个归还地点`,
        )
      }
      for (const id of lineEvidence) {
        const evidence = findEvidence(s, id)
        if (evidence.upload_status !== 'uploaded') {
          throw new ApiError('GATE_EVIDENCE_REQUIRED', '存在未上传成功的归还照片，请重新上传')
        }
      }
      return { line, instance, lineLocation, lineEvidence }
    })

    const occurredAt = demoNow()
    let anchorRecordId: string | null = null
    for (const { line, instance, lineLocation, lineEvidence } of prepared) {
      line.line_status = 'awaiting_inspection'
      instance.physical_status = 'awaiting_inspection'
      const recordId = nextId(
        'HND',
        s.handover_records.map((item) => item.record_id),
      )
      if (!anchorRecordId) anchorRecordId = recordId
      s.handover_records.push({
        record_id: recordId,
        line_id: line.line_id,
        kind: 'receive',
        operator_id: user.user_id,
        occurred_at: occurredAt,
        location_description: lineLocation,
        evidence_id: lineEvidence[0] ?? null,
        evidence_ids: lineEvidence,
      })
      for (const id of lineEvidence) {
        const evidence = findEvidence(s, id)
        if (!evidence.target_type) {
          evidence.target_type = 'handover'
          evidence.target_id = recordId
        }
      }
      appendAudit(s, user.user_id, 'receive', 'line', line.line_id, '确认收到，转待验收')
    }
  })
}

export async function recordReturnEvidence(
  lineIds: string[],
  input: ReceiveInput,
): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const evidenceIds = [...new Set(input.evidence_ids ?? [])]
    const location = input.location_description?.trim() || null
    if (evidenceIds.length === 0 && !location) {
      throw new ApiError('FORM_INVALID', '请上传照片或填写位置描述')
    }
    for (const evidenceId of evidenceIds) {
      const evidence = findEvidence(s, evidenceId)
      if (evidence.upload_status !== 'uploaded') {
        throw new ApiError('GATE_EVIDENCE_REQUIRED', '照片还没有上传成功，请重新上传')
      }
    }
    const matchedRecords = lineIds
      .map((lineId) =>
        s.handover_records.find((item) => item.line_id === lineId && item.kind === 'receive'),
      )
      .filter((record): record is HandoverRecord => Boolean(record))
    if (matchedRecords.length === 0) throw new ApiError('NOT_FOUND', '没有可补录的归还交接记录')

    for (const record of matchedRecords) {
      record.evidence_ids = evidenceIds
      record.evidence_id = evidenceIds[0] ?? null
      record.location_description = location
    }
    const anchor = matchedRecords[0]
    if (anchor) {
      for (const evidenceId of evidenceIds) {
        const evidence = findEvidence(s, evidenceId)
        evidence.target_type = 'handover'
        evidence.target_id = anchor.record_id
      }
    }
    appendAudit(s, user.user_id, 'receive', 'line', lineIds[0] ?? '', '补录本批归还留证')
  })
}

export async function inspect(lineId: string, result: InspectionInput): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const line = findLine(s, lineId)
    const instance = findInstance(s, line.instance_id)
    if (line.line_status !== 'awaiting_inspection') {
      throw new ApiError('LINE_STATE_INVALID', '只有待验收的明细可以提交验收')
    }
    if (instance.physical_status !== 'awaiting_inspection') {
      throw new ApiError('LINE_STATE_INVALID', `${instance.asset_code} 当前不是待验收状态`)
    }

    const uploaded = result.evidence_ids.map((id) => findEvidence(s, id))
    for (const evidence of uploaded) {
      if (evidence.upload_status !== 'uploaded') {
        throw new ApiError('GATE_EVIDENCE_REQUIRED', '存在未上传成功的照片，请重新上传')
      }
    }

    // Damage and missing accessories are independent outcomes and may co-exist.
    const missing = result.missing_items.filter((item) => item.actual_qty < item.expected_qty)
    const damage = result.damage

    if (!damage && missing.length === 0 && result.result === 'abnormal') {
      throw new ApiError('GATE_DAMAGE_INCOMPLETE', '异常验收至少选一项：损坏 / 配件缺失')
    }

    if (damage) {
      if (!damage.description.trim()) {
        throw new ApiError('GATE_DAMAGE_INCOMPLETE', '请填写损坏部位与具体故障描述')
      }
      if (damage.responsibility_kind === 'user' && !damage.responsible_user_id) {
        throw new ApiError('GATE_RESPONSIBILITY_REQUIRED', '请选择具体责任人，或标记为无过失/自然损耗')
      }
      const closeups = uploaded.filter(
        (evidence) => evidence.purpose === 'damage_closeup' && evidence.upload_status === 'uploaded',
      )
      if (closeups.length === 0) {
        throw new ApiError('GATE_EVIDENCE_REQUIRED', '损坏定损必须上传至少一张特写')
      }
    }

    // Missing accessories need no close-up: SRS UC-04 E1 only asks for an optional photo.
    if (!damage && missing.length === 0 && uploaded.length === 0 && !result.location_description?.trim()) {
      // The overall photo or location belongs to the batch return receipt. Inspect
      // only confirms the batch has one, so a whole batch passes in one click.
      const receipt = s.handover_records.find(
        (record) => record.line_id === line.line_id && record.kind === 'receive',
      )
      const hasReceiptEvidence =
        (receipt?.evidence_ids?.length ?? 0) > 0 ||
        Boolean(receipt?.location_description?.trim())
      if (!hasReceiptEvidence) {
        throw new ApiError(
          'GATE_EVIDENCE_REQUIRED',
          '本批缺归还留证：补一张总体照片或位置描述即可',
        )
      }
    }

    const inspectionId = nextId(
      'INS',
      s.inspection_records.map((item) => item.inspection_id),
    )
    const abnormal = Boolean(damage) || missing.length > 0
    const noteParts: string[] = []
    if (damage?.description.trim()) noteParts.push(damage.description.trim())
    if (missing.length > 0) noteParts.push(`缺件 ${missing.length} 项`)

    s.inspection_records.push({
      inspection_id: inspectionId,
      line_id: line.line_id,
      result: abnormal ? 'abnormal' : 'intact',
      inspector_id: user.user_id,
      inspected_at: demoNow(),
      version: 1,
      is_current: true,
      previous_inspection_id: null,
      note: abnormal ? noteParts.join('；') : '外观与功能正常',
      missing_items: missing,
    })

    let damageId: string | null = null
    if (damage) {
      damageId = nextId(
        'DMG',
        s.damage_records.map((item) => item.damage_id),
      )
      s.damage_records.push({
        damage_id: damageId,
        inspection_id: inspectionId,
        severity: damage.severity,
        description: damage.description.trim(),
        responsibility_kind: damage.responsibility_kind,
        responsible_user_id:
          damage.responsibility_kind === 'user' ? damage.responsible_user_id : null,
        created_at: demoNow(),
      })
    }

    for (const evidence of uploaded) {
      if (evidence.purpose === 'damage_closeup' && damageId) {
        evidence.target_type = 'damage'
        evidence.target_id = damageId
      } else {
        evidence.target_type = 'inspection'
        evidence.target_id = inspectionId
      }
    }

    line.line_status = 'inspected'
    // Only real damage sends the device to repair; a missing accessory leaves it usable.
    instance.physical_status = damage ? 'under_repair' : 'available'
    releaseReservation(s, line.line_id)
    if (damage) {
      markAffectedReservations(
        s,
        instance.instance_id,
        'damage_inspection',
        damage.description.trim(),
        user.user_id,
      )
    }
    maybeCompleteRequest(s, findRequest(s, line.request_id))
    appendAudit(
      s,
      user.user_id,
      'inspect',
      'line',
      line.line_id,
      !abnormal
        ? '完好验收，释放占用'
        : damage
          ? '损坏验收，转待维修'
          : '缺件验收，设备仍可使用',
    )
  })
}


/** Loss closure: admin registers, the lead confirms, then the line is closed for good. */
export async function closeLoss(projectId: string, lineId: string, reason: string): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    if (!reason.trim()) throw new ApiError("REASON_REQUIRED", "请写明遗失原因")
    const line = findLine(s, lineId)
    const project = projectOfRequest(s, line.request_id)
    if (project.project_id !== projectId) {
      throw new ApiError("NOT_FOUND", "该明细不属于这个项目")
    }
    if (line.line_status !== "checked_out") {
      throw new ApiError("LINE_STATE_INVALID", "只有已出库的设备可以登记遗失")
    }
    if (s.loss_closures.some((item) => item.line_id === lineId && item.status === "pending")) {
      throw new ApiError("LINE_STATE_INVALID", "这台设备已提交遗失，等待负责人确认")
    }
    const closureId = nextId(
      "LOS",
      s.loss_closures.map((item) => item.closure_id),
    )
    s.loss_closures.push({
      closure_id: closureId,
      line_id: lineId,
      reason: reason.trim(),
      admin_id: user.user_id,
      lead_id: project.equipment_lead_id,
      confirmed_at: null,
      status: "pending",
    })
    s.inbox_items.push({
      inbox_id: nextId(
        "INB",
        s.inbox_items.map((item) => item.inbox_id),
      ),
      kind: "loss_confirmation",
      project_id: project.project_id,
      project_name: project.name,
      line_id: lineId,
      asset_code: findInstance(s, line.instance_id).asset_code,
      summary: `${findInstance(s, line.instance_id).asset_code} 遗失关闭确认`,
      detail: reason.trim(),
      target_user_id: project.equipment_lead_id,
      status: "pending",
      created_at: demoNow(),
    })
    appendAudit(s, user.user_id, "close_loss", "line", lineId, "登记遗失，等待负责人确认")
  })
}

/** Lead answers a loss closure; confirming closes the line and retires the device. */
export async function confirmLoss(
  lineId: string,
  decision: "confirmed" | "rejected",
): Promise<void> {
  return write(() => {
    const user = actor()
    const s = store()
    const closure = s.loss_closures.find(
      (item) => item.line_id === lineId && item.status === "pending",
    )
    if (!closure) throw new ApiError("NOT_FOUND", "没有找到这条遗失记录")
    if (closure.lead_id !== user.user_id) {
      throw new ApiError("FORBIDDEN", "只有本项目负责人可以确认遗失")
    }
    if (closure.status !== "pending") {
      throw new ApiError("LINE_STATE_INVALID", "这条遗失记录已经处理过")
    }
    const line = findLine(s, closure.line_id)
    const instance = findInstance(s, line.instance_id)
    closure.status = decision
    closure.confirmed_at = demoNow()
    if (decision === "confirmed") {
      line.line_status = "closed_lost"
      instance.physical_status = "retired"
      releaseReservation(s, line.line_id)
      markAffectedReservations(s, instance.instance_id, "loss", closure.reason, user.user_id)
      maybeCompleteRequest(s, findRequest(s, line.request_id))
    }
    for (const item of s.inbox_items) {
      if (item.line_id === closure.line_id && item.kind === "loss_confirmation" && item.status === "pending") {
        item.status = "handled"
      }
    }
    appendAudit(
      s,
      user.user_id,
      "close_loss",
      "line",
      closure.line_id,
      decision === "confirmed" ? "负责人确认遗失，明细关闭" : "负责人拒绝遗失，回到已出库",
    )
  })
}

/** a3 #22: repair back to stock, or retire. Both are asset operations, not re-inspection. */
export async function completeRepair(instanceId: string, note: string): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const instance = findInstance(s, instanceId)
    if (instance.physical_status !== "under_repair") {
      throw new ApiError("LINE_STATE_INVALID", "只有待维修的设备可以登记维修完成")
    }
    instance.physical_status = "available"
    instance.condition = note.trim() || instance.condition
    appendAudit(s, user.user_id, "complete_repair", "asset", instanceId, "维修完成，转可使用")
  })
}

export async function retireDevice(
  instanceId: string,
  reasonOrInput: string | RetireDeviceInput,
): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const instance = findInstance(s, instanceId)
    const input: RetireDeviceInput =
      typeof reasonOrInput === 'string'
        ? {
            kind: instance.physical_status === 'under_repair' ? 'damage_scrap' : 'obsolete',
            reason: reasonOrInput,
          }
        : reasonOrInput
    const reason = input.reason.trim()
    if (!reason) throw new ApiError('REASON_REQUIRED', '请写明原因')
    if (instance.physical_status === 'retired') {
      throw new ApiError('LINE_STATE_INVALID', '该设备已经弃用')
    }
    if (instance.physical_status === 'in_use' || instance.physical_status === 'awaiting_inspection') {
      throw new ApiError('LINE_STATE_INVALID', '设备在借或待验收，不能直接弃用')
    }
    if (input.kind === 'damage_scrap' && instance.physical_status !== 'under_repair') {
      throw new ApiError('LINE_STATE_INVALID', '损坏报废只能从「待维修」状态发起')
    }
    if (input.kind === 'obsolete' && instance.physical_status !== 'available') {
      throw new ApiError('LINE_STATE_INVALID', '非损坏性淘汰仅适用于「可使用」状态的在库设备')
    }
    instance.physical_status = 'retired'
    markAffectedReservations(
      s,
      instance.instance_id,
      input.kind === 'damage_scrap' ? 'scrap' : 'retire',
      reason,
      user.user_id,
    )
    appendAudit(
      s,
      user.user_id,
      'retire_device',
      'asset',
      instanceId,
      `${RETIRE_KIND_LABELS[input.kind]}：${reason}`,
    )
  })
}

/**
 * One-click pass (ADR-0008): the batch return receipt already covers evidence, so
 * every pending line can be accepted as intact in one action. Per-line failures
 * are collected instead of thrown, so one bad device cannot block the rest.
 */
export async function inspectMany(
  lineIds: string[],
  result: InspectionInput,
): Promise<{ done: number; failed: { lineId: string; message: string }[] }> {
  const settled = await Promise.allSettled(lineIds.map((lineId) => inspect(lineId, result)))
  const failed = settled.flatMap((item, index) =>
    item.status === 'rejected'
      ? [
          {
            lineId: lineIds[index],
            message:
              item.reason instanceof ApiError ? item.reason.message : '验收没有成功，请重试一次',
          },
        ]
      : [],
  )
  return { done: lineIds.length - failed.length, failed }
}

export async function archiveProject(projectId: string): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const project = findProject(s, projectId)
    if (project.project_status === 'archived') {
      throw new ApiError('PROJECT_STATE_INVALID', '项目已归档')
    }
    if (project.project_status !== 'completed') {
      throw new ApiError('PROJECT_STATE_INVALID', '只有已完成的项目可以归档')
    }
    const requests = s.borrow_requests.filter((item) => item.project_id === projectId)
    if (requests.some((request) => request.request_status === 'pending_approval')) {
      throw new ApiError('GATE_PENDING_REQUEST', '还有待审批或待确认的申请')
    }
    const openLines = s.borrow_lines.filter((line) => {
      const request = requests.find((item) => item.request_id === line.request_id)
      if (!request) return false
      if (request.request_status === 'rejected') return false
      return !TERMINAL_LINE_STATUSES.includes(line.line_status)
    })
    if (openLines.length > 0) {
      throw new ApiError(
        'GATE_OPEN_LINES',
        `还有 ${openLines.length} 件未完成（待出库/已出库/待验收）`,
      )
    }
    project.project_status = 'archived'
    appendAudit(s, user.user_id, 'archive', 'project', project.project_id, '项目归档')
  })
}

/** Extension: P6 「标记拍摄完毕」; requires every line to be terminal. */
export async function markProjectCompleted(projectId: string): Promise<void> {
  return write(() => {
    const user = actor()
    const s = store()
    const project = findProject(s, projectId)
    requireProjectLead(project, user)
    if (project.project_status !== 'active') {
      throw new ApiError(
        'PROJECT_STATE_INVALID',
        `项目当前为「${PROJECT_STATUS_LABELS[project.project_status]}」，不能标记拍摄完毕`,
      )
    }
    const requests = s.borrow_requests.filter((item) => item.project_id === projectId)
    const lines = s.borrow_lines.filter((line) =>
      requests.some((request) => request.request_id === line.request_id),
    )
    const open = lines.filter((line) => !TERMINAL_LINE_STATUSES.includes(line.line_status))
    if (open.length > 0) {
      throw new ApiError('GATE_OPEN_LINES', `还有 ${open.length} 件设备未归还或未验收`)
    }
    project.project_status = 'completed'
    appendAudit(s, user.user_id, 'mark_completed', 'project', project.project_id, '负责人标记拍摄完毕')
  })
}

/** Extension: P6 「重开原单」; same REQ, supports initial & supplement, lines reset to 待核查 (CR-14). */
export async function resubmitRequest(
  requestId: string,
  input?: ResubmitRequestInput,
): Promise<Batch> {
  return write(() => {
    const user = actor()
    const s = store()
    const request = findRequest(s, requestId)
    const project = findProject(s, request.project_id)
    requireProjectLead(project, user)
    if (request.request_status !== 'rejected' && request.request_status !== 'draft') {
      throw new ApiError('BATCH_STATE_INVALID', '只有已驳回或转草稿的申请可以重开原单', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (project.project_status === 'archived') {
      throw new ApiError('PROJECT_STATE_INVALID', '项目已归档，不能重开申请')
    }
    if (input?.expected_version !== undefined && request.version !== input.expected_version) {
      throw new ApiError('CONFLICT_VERSION', '申请版本已变化，请刷新后再试', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    const existingPending = s.borrow_requests.find(
      (item) =>
        item.project_id === project.project_id &&
        item.request_id !== request.request_id &&
        item.request_status === 'pending_approval',
    )
    if (existingPending) {
      throw new ApiError(
        'GATE_PENDING_REQUEST',
        `本项目已有待审批申请 ${existingPending.request_id}，不能同时重提另一单`,
      )
    }

    const activeLines = s.borrow_lines.filter(
      (item) => item.request_id === requestId && item.line_status !== 'cancelled',
    )
    const start = input?.planned_start ?? activeLines[0]?.planned_start ?? project.planned_start
    const end = input?.planned_end ?? activeLines[0]?.planned_end ?? project.planned_end
    const instanceIds = input?.instance_ids ?? activeLines.map((line) => line.instance_id)
    validateLineSelection(s, instanceIds, start, end, request.request_id)

    if (input?.instance_ids) {
      // Compute maxLine BEFORE removing active lines so newly allocated IDs never collide or reuse deleted IDs.
      let maxLine = 0
      for (const line of s.borrow_lines) {
        const match = /(\d+)$/.exec(line.line_id)
        if (match && match[1]) maxLine = Math.max(maxLine, Number(match[1]))
      }
      for (let index = s.borrow_lines.length - 1; index >= 0; index -= 1) {
        const line = s.borrow_lines[index]
        if (line && line.request_id === requestId && line.line_status !== 'cancelled') {
          s.borrow_lines.splice(index, 1)
        }
      }
      const now = demoNow()
      instanceIds.forEach((instanceId, index) => {
        s.borrow_lines.push({
          line_id: 'LINE-' + String(maxLine + 1 + index).padStart(4, '0'),
          request_id: request.request_id,
          instance_id: instanceId,
          planned_start: start,
          planned_end: end,
          line_status: 'pending_review',
          review_result: 'unreviewed',
          lead_confirmation: 'not_applicable',
          revision: 1,
          previous_instance_id: null,
          previous_planned_start: null,
          previous_planned_end: null,
          change_reason: null,
          return_id: null,
          created_at: now,
        })
      })
    } else {
      for (const line of activeLines) {
        line.planned_start = start
        line.planned_end = end
        line.line_status = 'pending_review'
        line.review_result = 'unreviewed'
        line.lead_confirmation = 'not_applicable'
        line.revision += 1
      }
    }

    if (input?.application_note?.trim()) request.note = input.application_note.trim()
    request.request_status = 'pending_approval'
    request.submitted_at = demoNow()
    request.decided_at = null
    request.reject_reason = null
    request.version += 1
    if (request.request_type === 'initial') {
      project.planned_start = start
      project.planned_end = end
      project.project_status = 'pending_approval'
    }
    appendAudit(s, user.user_id, 'resubmit', 'request', request.request_id, '重开原单，明细重置为待核查')
    return buildBatch(s, request)
  })
}

/** Rejected batch → draft, so the lead can edit it in P7 before resubmitting (CR-14). */
export async function reopenRequestAsDraft(
  requestId: string,
  expectedVersion?: number,
): Promise<Batch> {
  return write(() => {
    const user = actor()
    const s = store()
    const request = findRequest(s, requestId)
    const project = findProject(s, request.project_id)
    requireProjectLead(project, user)
    if (request.request_status !== 'rejected') {
      throw new ApiError('BATCH_STATE_INVALID', '只有已驳回的申请可以转为草稿', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (expectedVersion !== undefined && request.version !== expectedVersion) {
      throw new ApiError('CONFLICT_VERSION', '申请版本已变化，请刷新后再试', {
        currentVersion: request.version,
        latestState: buildBatch(s, request),
      })
    }
    if (project.project_status === 'archived') {
      throw new ApiError('PROJECT_STATE_INVALID', '项目已归档，不能修改申请')
    }
    const existingPending = s.borrow_requests.find(
      (item) =>
        item.project_id === project.project_id &&
        item.request_id !== request.request_id &&
        item.request_status === 'pending_approval',
    )
    if (existingPending) {
      throw new ApiError(
        'GATE_PENDING_REQUEST',
        `本项目已有待审批申请 ${existingPending.request_id}，请等待处理后再修改重提`,
      )
    }
    request.request_status = 'draft'
    request.decided_at = null
    if (request.request_type === 'initial') {
      project.project_status = 'draft'
    }
    for (const line of s.borrow_lines.filter(
      (item) => item.request_id === requestId && item.line_status !== 'cancelled',
    )) {
      line.line_status = 'pending_review'
      line.review_result = 'unreviewed'
      line.lead_confirmation = 'not_applicable'
      line.revision += 1
    }
    appendAudit(s, user.user_id, 'reopen_draft', 'request', request.request_id, '驳回后转草稿，等待修改')
    return buildBatch(s, request)
  })
}

/* ------------------------------------------------------------------ *
 * Assets / AI / inbox / evidence
 * ------------------------------------------------------------------ */

export async function createAsset(input: CreateAssetInput): Promise<EquipmentInstance> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const assetCode = input.asset_code.trim().toUpperCase()
    if (!/^[A-Z]{2,4}-\d{4}$/.test(assetCode)) {
      throw new ApiError('FORM_INVALID', '编号格式为字母 + 4 位流水，例如 CAM-0004')
    }
    if (s.equipment_instances.some((item) => item.asset_code === assetCode)) {
      throw new ApiError('CONFLICT', '编号已存在，请检查流水号')
    }
    const type = s.equipment_types.find((item) => item.type_id === input.type_id)
    if (!type) throw new ApiError('NOT_FOUND', '所选型号不存在，请刷新后重试')
    const storage = input.storage_location.trim()
    if (!storage) throw new ApiError('FORM_INVALID', '请填写储位，例如 A 柜-第 2 层-05 号格')
    if (!input.evidence_id) {
      throw new ApiError('GATE_EVIDENCE_REQUIRED', '请先上传至少一张外观特写')
    }
    const evidence = findEvidence(s, input.evidence_id)
    if (evidence.upload_status !== 'uploaded') {
      throw new ApiError('GATE_EVIDENCE_REQUIRED', '照片还没有上传成功，请重新上传')
    }
    const instance: EquipmentInstance = {
      instance_id: assetCode,
      asset_code: assetCode,
      type_id: type.type_id,
      physical_status: 'available',
      storage_location: storage,
      condition: input.condition.trim() || '九成新',
      serial_number: input.serial_number.trim(),
      commissioned_at: currentDemoDate(),
      note: input.note.trim(),
    }
    s.equipment_instances.push(instance)
    evidence.purpose = 'baseline'
    evidence.target_type = 'instance'
    evidence.target_id = instance.instance_id
    appendAudit(
      s,
      user.user_id,
      'create_asset',
      'instance',
      instance.instance_id,
      '添加新设备 ' + assetCode,
    )
    return { ...instance }
  })
}

export async function listAssets(): Promise<AssetView[]> {
  return read(() => {
    actor()
    const s = store()
    return [...s.equipment_instances]
      .sort((a, b) => a.asset_code.localeCompare(b.asset_code))
      .map((instance) => assetView(s, instance.instance_id))
  })
}

function buildAssetDetail(s: SeedData, instance: EquipmentInstance): AssetDetail {
  const type = s.equipment_types.find((item) => item.type_id === instance.type_id)
  if (!type) throw new ApiError('NOT_FOUND', `设备类型 ${instance.type_id} 不存在`)
  const lineIds = s.borrow_lines
    .filter((line) => line.instance_id === instance.instance_id)
    .map((line) => line.line_id)
  return {
    asset: assetView(s, instance.instance_id),
    type,
    reservations: s.reservations
      .filter((item) => item.instance_id === instance.instance_id)
      .sort((a, b) => b.start_date.localeCompare(a.start_date)),
    handovers: s.handover_records
      .filter((item) => lineIds.includes(item.line_id))
      .sort((a, b) => b.occurred_at.localeCompare(a.occurred_at))
      .map((item) => ({ ...item, operator_name: userName(s, item.operator_id) })),
    inspections: s.inspection_records
      .filter((item) => lineIds.includes(item.line_id))
      .sort((a, b) => {
        const byTime = b.inspected_at.localeCompare(a.inspected_at)
        if (byTime !== 0) return byTime
        return b.version - a.version
      })
      .map((item) => ({
        ...item,
        inspector_name: userName(s, item.inspector_id),
        amended_by_name: item.amended_by ? userName(s, item.amended_by) : null,
        damage:
          s.damage_records.find((damage) => damage.inspection_id === item.inspection_id) ?? null,
      })),
    loss_closure:
      s.loss_closures.find((closure) => lineIds.includes(closure.line_id)) ?? null,
    evidence: s.evidence
      .filter(
        (item) =>
          (item.target_type === 'instance' && item.target_id === instance.instance_id) ||
          (item.target_type === 'handover' &&
            s.handover_records.some(
              (record) => record.record_id === item.target_id && lineIds.includes(record.line_id),
            )) ||
          (item.target_type === 'damage' &&
            (item.target_id === instance.instance_id ||
              s.damage_records.some(
                (damage) =>
                  damage.damage_id === item.target_id &&
                  s.inspection_records.some(
                    (inspection) =>
                      inspection.inspection_id === damage.inspection_id &&
                      lineIds.includes(inspection.line_id),
                  ),
              ))) ||
          // Intact-return and amended photos bind straight to the inspection record.
          (item.target_type === 'inspection' &&
            s.inspection_records.some(
              (inspection) =>
                inspection.inspection_id === item.target_id &&
                lineIds.includes(inspection.line_id),
            )),
      )
      .sort((a, b) => b.uploaded_at.localeCompare(a.uploaded_at)),
    audit: s.audit_entries
      .filter(
        (item) =>
          item.target_id === instance.instance_id ||
          (item.target_type === 'line' && lineIds.includes(item.target_id)),
      )
      .sort((a, b) => b.occurred_at.localeCompare(a.occurred_at)),
    accessories: s.accessory_items.filter((item) => item.instance_id === instance.instance_id),
    disruptions: ensureDisruptions(s)
      .filter((item) => item.instance_id === instance.instance_id)
      .sort((a, b) => b.created_at.localeCompare(a.created_at)),
  }
}

export async function getAsset(code: string): Promise<AssetDetail> {
  return read(() => {
    actor()
    const s = store()
    const instance = s.equipment_instances.find((item) => item.asset_code === code)
    if (!instance) throw new ApiError('NOT_FOUND', `设备 ${code} 不存在`)
    return buildAssetDetail(s, instance)
  })
}

export async function uploadEvidence(input: UploadEvidenceInput): Promise<Evidence> {
  return write(() => {
    actor()
    const s = store()
    let objectReference = input.object_reference?.trim() ?? ''
    if (input.file) {
      if (input.file.size > 5 * 1024 * 1024) {
        throw new ApiError('PAYLOAD_TOO_LARGE', '单张图片不能超过 5 MB')
      }
      if (!objectReference) {
        objectReference =
          typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function'
            ? URL.createObjectURL(input.file)
            : `uploads/${input.file.name}`
      }
    }
    if (!objectReference) {
      throw new ApiError('GATE_EVIDENCE_REQUIRED', '请选择照片或填写文件引用')
    }
    const evidence: Evidence = {
      evidence_id: nextId(
        'EV',
        s.evidence.map((item) => item.evidence_id),
      ),
      purpose: input.purpose,
      upload_status: 'uploaded',
      object_reference: objectReference,
      target_type: null,
      target_id: null,
      uploaded_at: demoNow(),
    }
    s.evidence.push(evidence)
    return { ...evidence }
  })
}

export async function suggest(
  description: string,
  _projectId?: string,
  settings?: AiRequestSettings,
): Promise<SuggestResponse> {
  return read(() => {
    actor()
    const s = store()
    // Mirror the real backend: BYOK means no key ⇒ refuse before generating.
    if (!settings?.api_key?.trim()) {
      throw new ApiError('AI_KEY_REQUIRED', '未配置 AI API Key，请先在「API 设置」中填写')
    }
    const text = description.trim().toLowerCase()
    if (text.length < 4) {
      return { suggestions: [], degraded: false, degrade_reason: null, quota_remaining: 20 }
    }

    const picks: Array<{ typeId: string; quantity: number; reason: string }> = []
    picks.push({ typeId: 'T-CAM-A7M4', quantity: 1, reason: '主机位：全画幅机身，适配多数拍摄场景' })
    if (text.includes('夜') || text.includes('灯') || text.includes('暗')) {
      picks.push({ typeId: 'T-LGT-300B', quantity: 1, reason: '夜景补光：可调色温 300W 灯体' })
    } else {
      picks.push({ typeId: 'T-LGT-300D', quantity: 1, reason: '室内补光：标准 5500K 灯体' })
    }
    if (text.includes('访谈') || text.includes('采访') || text.includes('人声') || text.includes('口播')) {
      picks.push({ typeId: 'T-AUD-LAV', quantity: 1, reason: '人物收音：双通道无线领夹' })
    }
    if (text.includes('运动') || text.includes('远') || text.includes('长焦') || text.includes('舞台')) {
      picks.push({ typeId: 'T-LEN-70200', quantity: 1, reason: '远摄机位：70-200mm 覆盖运动与舞台' })
    } else {
      picks.push({ typeId: 'T-LEN-2470', quantity: 1, reason: '标准变焦：覆盖中近景与空镜' })
    }
    if (text.includes('稳定') || text.includes('三脚架') || text.includes('固定')) {
      picks.push({ typeId: 'T-SUP-TRI', quantity: 1, reason: '支撑：液压云台三脚架，最大承重 8kg' })
    }
    picks.push({ typeId: 'T-BAT-FZ100', quantity: 2, reason: '防漏配件：按机身数量配双电' })
    picks.push({ typeId: 'T-DAT-SD', quantity: 2, reason: '防漏配件：128GB V90 存储卡' })

    const suggestions: Suggestion[] = picks.map((pick, index) => {
      const type = s.equipment_types.find((item) => item.type_id === pick.typeId)
      return {
        suggestion_id: `SUG-${String(index + 1).padStart(2, '0')}`,
        type_id: pick.typeId,
        type_name: type?.name ?? pick.typeId,
        category_code: type?.category_code ?? 'CAM',
        quantity: pick.quantity,
        reason: pick.reason,
        matched: Boolean(type),
        compatibility: type ? 'match' : 'unknown',
      }
    })
    return { suggestions, degraded: false, degrade_reason: null, quota_remaining: 20 }
  })
}

export async function listInbox(): Promise<InboxItem[]> {
  return read(() => {
    const user = actor()
    const s = store()
    return s.inbox_items
      .filter((item) => item.target_user_id === user.user_id && item.status === 'pending')
      .sort((a, b) => b.created_at.localeCompare(a.created_at))
  })
}

/** Extension: P10 account table read model (no mutation). */
export async function listSystemAccounts(): Promise<User[]> {
  return read(() => {
    requireSystemAdmin()
    return [...store().users]
  })
}

function normalizeAccount(raw: string): string {
  const account = raw.trim().toLowerCase()
  if (!/^[a-z0-9]{2,20}$/.test(account)) {
    throw new ApiError('FORM_INVALID', '账号为 2–20 位小写字母或数字')
  }
  return account
}

function ensureAccountAvailable(
  s: SeedData,
  account: string,
  exceptUserId: string | null = null,
): void {
  const taken = s.users.some(
    (item) => item.account === account && item.user_id !== exceptUserId,
  )
  if (taken) throw new ApiError('CONFLICT', '账号已存在')
}

function validateAccountPassword(password: string): void {
  if (password.length < 8 || new TextEncoder().encode(password).length > 72) {
    throw new ApiError('FORM_INVALID', '密码需至少 8 位且不超过 72 字节')
  }
}

/** Extension: P10 create command. New accounts start enabled and have never logged in. */
export async function createAccount(input: CreateAccountInput): Promise<User> {
  return write(() => {
    const admin = requireSystemAdmin()
    const s = store()
    const account = normalizeAccount(input.account)
    ensureAccountAvailable(s, account)
    const displayName = input.display_name.trim()
    if (!displayName) throw new ApiError('FORM_INVALID', '请填写姓名')
    validateAccountPassword(input.password)
    const user: User = {
      user_id: nextId('u', s.users.map((item) => item.user_id)),
      account,
      display_name: displayName,
      system_role: input.system_role,
      enabled: true,
      last_login_at: null,
    }
    s.users.push(user)
    appendAudit(s, admin.user_id, 'create_account', 'user', user.user_id, `创建账号 ${account}`)
    return { ...user }
  })
}

/** Extension: P10 edit command. The signed-in account can never be disabled here. */
export async function updateAccount(
  userId: string,
  input: UpdateAccountInput,
): Promise<User> {
  return write(() => {
    const admin = requireSystemAdmin()
    const s = store()
    const user = s.users.find((item) => item.user_id === userId)
    if (!user) throw new ApiError('NOT_FOUND', `账号 ${userId} 不存在`)
    if (user.user_id === admin.user_id && !input.enabled) {
      throw new ApiError('FORBIDDEN', '不能停用当前登录账号')
    }
    const account = normalizeAccount(input.account)
    ensureAccountAvailable(s, account, user.user_id)
    const displayName = input.display_name.trim()
    if (!displayName) throw new ApiError('FORM_INVALID', '请填写姓名')
    if (input.password !== undefined && input.password !== '') {
      validateAccountPassword(input.password)
    }
    const previousAccount = user.account
    user.account = account
    user.display_name = displayName
    user.system_role = input.system_role
    user.enabled = input.enabled
    appendAudit(
      s,
      admin.user_id,
      'update_account',
      'user',
      user.user_id,
      previousAccount === account
        ? `更新账号 ${account}`
        : `更新账号 ${previousAccount} → ${account}`,
    )
    return { ...user }
  })
}

/* ------------------------------------------------------------------ *
 * Part III extensions: asset lifecycle, SPU specs, amend, swap, disruptions
 * ------------------------------------------------------------------ */

export async function updateAssetBaseline(
  instanceId: string,
  evidenceId: string,
): Promise<AssetDetail> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const instance = findInstance(s, instanceId)
    const evidence = findEvidence(s, evidenceId)
    if (evidence.upload_status !== 'uploaded') {
      throw new ApiError('GATE_EVIDENCE_REQUIRED', '照片尚未上传成功，请重新上传')
    }
    evidence.purpose = 'baseline'
    evidence.target_type = 'instance'
    evidence.target_id = instance.instance_id
    appendAudit(
      s,
      user.user_id,
      'update_baseline',
      'asset',
      instance.instance_id,
      `更新外观基准图（${evidence.evidence_id}）`,
    )
    return buildAssetDetail(s, instance)
  })
}

export async function reportInternalDamage(
  instanceId: string,
  input: ReportInternalDamageInput,
): Promise<AssetDetail> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const instance = findInstance(s, instanceId)
    const reason = input.reason.trim()
    if (!reason) throw new ApiError('REASON_REQUIRED', '请填写库内损坏说明')
    if (instance.physical_status !== 'available') {
      throw new ApiError(
        'LINE_STATE_INVALID',
        `只有「可使用」状态的在库设备可以登记库内损坏（当前：${PHYSICAL_STATUS_LABELS[instance.physical_status]}）`,
      )
    }
    for (const evidenceId of input.evidence_ids ?? []) {
      const evidence = findEvidence(s, evidenceId)
      if (evidence.upload_status !== 'uploaded') {
        throw new ApiError('GATE_EVIDENCE_REQUIRED', '存在未上传成功的照片，请重新上传')
      }
      evidence.target_type = 'damage'
      evidence.target_id = instance.instance_id
    }
    instance.physical_status = 'under_repair'
    instance.condition = `待维修：${reason}`
    markAffectedReservations(s, instance.instance_id, 'internal_damage', reason, user.user_id)
    appendAudit(
      s,
      user.user_id,
      'report_internal_damage',
      'asset',
      instance.instance_id,
      `库内损坏登记：${reason}`,
    )
    return buildAssetDetail(s, instance)
  })
}

export async function upsertAccessory(
  instanceId: string,
  input: AccessoryInput,
  accessoryId?: string,
): Promise<AccessoryItem> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const instance = findInstance(s, instanceId)
    const name = input.name.trim()
    const unit = input.unit.trim()
    if (!name || !unit) throw new ApiError('FORM_INVALID', '请填写配件名称与计量单位')
    if (!Number.isInteger(input.expected_qty) || input.expected_qty < 1) {
      throw new ApiError('FORM_INVALID', '应配数量须为正整数')
    }
    if (accessoryId) {
      const existing = s.accessory_items.find(
        (item) => item.accessory_id === accessoryId && item.instance_id === instance.instance_id,
      )
      if (!existing) throw new ApiError('NOT_FOUND', `配件 ${accessoryId} 不存在`)
      existing.name = name
      existing.unit = unit
      existing.expected_qty = input.expected_qty
      appendAudit(
        s,
        user.user_id,
        'upsert_accessory',
        'asset',
        instance.instance_id,
        `修改配件 ${name} ×${input.expected_qty}${unit}`,
      )
      return { ...existing }
    }
    const created: AccessoryItem = {
      accessory_id: nextId(
        'ACC',
        s.accessory_items.map((item) => item.accessory_id),
      ),
      instance_id: instance.instance_id,
      name,
      unit,
      expected_qty: input.expected_qty,
    }
    s.accessory_items.push(created)
    appendAudit(
      s,
      user.user_id,
      'upsert_accessory',
      'asset',
      instance.instance_id,
      `新增配件 ${name} ×${input.expected_qty}${unit}`,
    )
    return { ...created }
  })
}

export async function deleteAccessory(accessoryId: string): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const index = s.accessory_items.findIndex((item) => item.accessory_id === accessoryId)
    if (index < 0) throw new ApiError('NOT_FOUND', `配件 ${accessoryId} 不存在`)
    const removed = s.accessory_items[index]
    if (!removed) return
    s.accessory_items.splice(index, 1)
    appendAudit(
      s,
      user.user_id,
      'delete_accessory',
      'asset',
      removed.instance_id,
      `删除配件 ${removed.name}`,
    )
  })
}

/** ISSUE-06: append-only amendment of inspection history资料; never changes `result` or `severity`. */
export async function amendInspection(
  inspectionId: string,
  input: AmendInspectionInput,
): Promise<InspectionRecord> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const oldRecord = s.inspection_records.find((item) => item.inspection_id === inspectionId)
    if (!oldRecord) throw new ApiError('NOT_FOUND', `验收记录 ${inspectionId} 不存在`)
    if (!oldRecord.is_current) {
      throw new ApiError('CONFLICT_VERSION', '仅可基于当前最新验收版本追加修订')
    }
    if (oldRecord.version !== input.expected_version) {
      throw new ApiError('CONFLICT_VERSION', '验收记录已被其他人修订，请刷新后再试', {
        currentVersion: oldRecord.version,
        latestState: oldRecord,
      })
    }
    const reason = input.reason.trim()
    if (!reason) throw new ApiError('REASON_REQUIRED', '请填写验收资料修订原因')

    const supplementIds = [...new Set(input.supplement_evidence_ids ?? [])]
    for (const evidenceId of supplementIds) {
      const evidence = findEvidence(s, evidenceId)
      if (evidence.upload_status !== 'uploaded') {
        throw new ApiError('GATE_EVIDENCE_REQUIRED', '补充照片尚未上传成功，请重新上传')
      }
    }

    const oldDamage = s.damage_records.find((item) => item.inspection_id === oldRecord.inspection_id)
    if (oldDamage && input.responsibility_kind === 'user' && !input.responsible_user_id) {
      throw new ApiError('GATE_RESPONSIBILITY_REQUIRED', '请选择具体责任人')
    }

    const newInspectionId = nextId(
      'INS',
      s.inspection_records.map((item) => item.inspection_id),
    )
    const now = demoNow()
    oldRecord.is_current = false

    const newRecord: InspectionRecord = {
      inspection_id: newInspectionId,
      line_id: oldRecord.line_id,
      result: oldRecord.result,
      inspector_id: oldRecord.inspector_id,
      inspected_at: oldRecord.inspected_at,
      version: oldRecord.version + 1,
      is_current: true,
      previous_inspection_id: oldRecord.inspection_id,
      note: input.note?.trim() || oldRecord.note,
      missing_items: oldRecord.missing_items.map((item) => ({ ...item })),
      amended_at: now,
      amended_by: user.user_id,
      amend_reason: reason,
      supplement_evidence_ids: supplementIds,
    }
    s.inspection_records.push(newRecord)

    if (oldDamage) {
      const nextRespKind = input.responsibility_kind ?? oldDamage.responsibility_kind
      const nextRespUser =
        nextRespKind === 'user'
          ? (input.responsible_user_id ?? oldDamage.responsible_user_id)
          : null
      s.damage_records.push({
        damage_id: nextId(
          'DMG',
          s.damage_records.map((item) => item.damage_id),
        ),
        inspection_id: newInspectionId,
        severity: oldDamage.severity,
        description: input.description?.trim() || oldDamage.description,
        responsibility_kind: nextRespKind,
        responsible_user_id: nextRespUser,
        created_at: now,
      })
    }

    for (const evidenceId of supplementIds) {
      const evidence = findEvidence(s, evidenceId)
      evidence.target_type = 'inspection'
      evidence.target_id = newInspectionId
    }

    appendAudit(
      s,
      user.user_id,
      'amend_inspection',
      'line',
      oldRecord.line_id,
      `追加验收资料修订 v${newRecord.version}：${reason}`,
    )
    return { ...newRecord }
  })
}

export async function listEquipmentTypes(): Promise<EquipmentType[]> {
  return read(() => {
    actor()
    return store().equipment_types.map((item) => ({ ...item }))
  })
}

function formatVideoModesSummary(modes: VideoMode[]): string {
  if (modes.length === 0) return '未知'
  return modes
    .map((mode) => {
      const label =
        mode.width_px >= 3840 ? '4K' : mode.width_px >= 1920 ? '1080p' : `${mode.width_px}×${mode.height_px}`
      return `${label} ${mode.fps}fps`
    })
    .join(' / ')
}

export async function updateEquipmentTypeSpecs(
  typeId: string,
  specs: CategorySpecs,
): Promise<EquipmentType> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const type = s.equipment_types.find((item) => item.type_id === typeId)
    if (!type) throw new ApiError('NOT_FOUND', `设备型号 ${typeId} 不存在`)
    if (specs.kind !== type.category_code) {
      throw new ApiError('SPEC_INVALID', '规格类别与设备型号类别不一致')
    }

    if (specs.kind === 'CAM') {
      const seen = new Set<string>()
      for (const mode of specs.video_modes) {
        if (
          !Number.isInteger(mode.width_px) ||
          mode.width_px <= 0 ||
          !Number.isInteger(mode.height_px) ||
          mode.height_px <= 0 ||
          mode.fps <= 0
        ) {
          throw new ApiError('SPEC_INVALID', '视频模式的宽高必须为正整数，帧率必须大于 0')
        }
        const key = `${mode.width_px}x${mode.height_px}@${mode.fps}`
        if (seen.has(key)) throw new ApiError('SPEC_INVALID', `存在重复的视频模式组合：${key}`)
        seen.add(key)
      }
      type.fixed_category_attributes = {
        ...type.fixed_category_attributes,
        分辨率: specs.max_resolution?.trim() || type.fixed_category_attributes['分辨率'] || '未知',
        最高帧率: formatVideoModesSummary(specs.video_modes),
        传感器: specs.sensor_format?.trim() || type.fixed_category_attributes['传感器'] || '未知',
        镜头卡口: specs.lens_mount?.trim() || '未知',
        电池型号: specs.battery_model?.trim() || '未知',
      }
    } else if (specs.kind === 'LEN') {
      type.fixed_category_attributes = {
        ...type.fixed_category_attributes,
        焦距: specs.focal_length?.trim() || '未知',
        最大光圈: specs.max_aperture?.trim() || '未知',
        镜头卡口: specs.mount?.trim() || '未知',
        变焦: specs.is_zoom === null || specs.is_zoom === undefined ? '未知' : specs.is_zoom ? '是' : '否',
      }
    } else if (specs.kind === 'BAT') {
      type.fixed_category_attributes = {
        ...type.fixed_category_attributes,
        接口: specs.battery_model?.trim() || '未知',
        容量: specs.capacity_mah ? `${specs.capacity_mah}mAh` : '未知',
        电压: specs.voltage_v ? `${specs.voltage_v}V` : '未知',
      }
    } else {
      const mapped: Record<string, string> = {}
      for (const [key, val] of Object.entries(specs.fields)) {
        mapped[key] = val === null || val === undefined || val === '' ? '未知' : String(val)
      }
      type.fixed_category_attributes = mapped
    }

    type.structured_specs = JSON.parse(JSON.stringify(specs)) as CategorySpecs
    type.spec_schema_version = type.spec_schema_version ?? 1
    type.spec_revision = (type.spec_revision ?? 1) + 1
    appendAudit(
      s,
      user.user_id,
      'update_type_specs',
      'equipment_type',
      type.type_id,
      `更新 ${type.name} 结构化规格（r${type.spec_revision}）`,
    )
    return { ...type }
  })
}

export async function checkCompatibility(
  cameraTypeId: string,
  targetTypeId: string,
  requiredVideoMode?: VideoMode,
): Promise<CompatibilityResult> {
  return read(() => {
    actor()
    const s = store()
    const camera = s.equipment_types.find((item) => item.type_id === cameraTypeId)
    const target = s.equipment_types.find((item) => item.type_id === targetTypeId)
    if (!camera || !target) throw new ApiError('NOT_FOUND', '指定的设备型号不存在')
    const rev = Math.max(camera.spec_revision ?? 1, target.spec_revision ?? 1)
    const camSpecs = camera.structured_specs
    const targetSpecs = target.structured_specs

    if (requiredVideoMode) {
      if (!camSpecs || camSpecs.kind !== 'CAM') {
        return {
          status: 'unknown',
          rule_id: 'CAM_VIDEO_MODE',
          compared_fields: ['video_modes'],
          reason: `${camera.name} 缺少结构化视频模式规格`,
          spec_revision: rev,
        }
      }
      const hit = camSpecs.video_modes.some(
        (mode) =>
          mode.width_px === requiredVideoMode.width_px &&
          mode.height_px === requiredVideoMode.height_px &&
          mode.fps >= requiredVideoMode.fps,
      )
      if (hit) {
        return {
          status: 'match',
          rule_id: 'CAM_VIDEO_MODE',
          compared_fields: ['video_modes'],
          reason: `${camera.name} 已核实支持该分辨率与帧率组合`,
          spec_revision: rev,
        }
      }
      return {
        status: camSpecs.video_modes_complete ? 'mismatch' : 'unknown',
        rule_id: 'CAM_VIDEO_MODE',
        compared_fields: ['video_modes', 'video_modes_complete'],
        reason: camSpecs.video_modes_complete
          ? `${camera.name} 已核实完整模式清单中不包含该组合（不跨分辨率拼接帧率）`
          : `${camera.name} 视频模式列表尚未核对完整，请人工核查`,
        spec_revision: rev,
      }
    }

    if (camSpecs?.kind === 'CAM' && targetSpecs?.kind === 'LEN') {
      if (!camSpecs.lens_mount || !targetSpecs.mount) {
        return {
          status: 'unknown',
          rule_id: 'CAM_LEN_MOUNT',
          compared_fields: ['lens_mount', 'mount'],
          reason: '机身或镜头卡口规格未录入完整，请人工核对',
          spec_revision: rev,
        }
      }
      const same = camSpecs.lens_mount.toUpperCase() === targetSpecs.mount.toUpperCase()
      return {
        status: same ? 'match' : 'mismatch',
        rule_id: 'CAM_LEN_MOUNT',
        compared_fields: ['lens_mount', 'mount'],
        reason: same
          ? `卡口一致（${camSpecs.lens_mount}）`
          : `卡口不匹配：机身 ${camSpecs.lens_mount} 与镜头 ${targetSpecs.mount} 不可直连`,
        spec_revision: rev,
      }
    }

    if (camSpecs?.kind === 'CAM' && targetSpecs?.kind === 'BAT') {
      if (!camSpecs.battery_model || !targetSpecs.battery_model) {
        return {
          status: 'unknown',
          rule_id: 'CAM_BAT_MODEL',
          compared_fields: ['battery_model'],
          reason: '机身或电池型号规格未录入完整，请人工核对',
          spec_revision: rev,
        }
      }
      const same = camSpecs.battery_model.toUpperCase() === targetSpecs.battery_model.toUpperCase()
      return {
        status: same ? 'match' : 'mismatch',
        rule_id: 'CAM_BAT_MODEL',
        compared_fields: ['battery_model'],
        reason: same
          ? `电池型号一致（${camSpecs.battery_model}）`
          : `电池型号不匹配：机身需 ${camSpecs.battery_model}，电池为 ${targetSpecs.battery_model}`,
        spec_revision: rev,
      }
    }

    return {
      status: 'unknown',
      rule_id: 'GENERIC_NO_RULE',
      compared_fields: [],
      reason: '该品类组合暂无自动匹配规则，请人工确认',
      spec_revision: rev,
    }
  })
}

/** CR-18 / UC-12 Scheme A: field emergency swap (receive faulty device + direct checkout same-SPU spare). */
export async function emergencySwap(input: EmergencySwapInput): Promise<EmergencySwapResult> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const faultyLine = findLine(s, input.faulty_line_id)
    const request = findRequest(s, faultyLine.request_id)
    const project = findProject(s, request.project_id)
    requireNonLeadManager(project, user)

    if (!input.fault_reason.trim()) {
      throw new ApiError('REASON_REQUIRED', '请填写现场故障原因')
    }
    if (!input.lead_confirmed) {
      throw new ApiError('GATE_CONFIRMATION_PENDING', '应急换机须取得项目设备负责人现场确认')
    }
    if (faultyLine.line_status !== 'checked_out') {
      throw new ApiError('LINE_STATE_INVALID', '只有「已出库」状态的设备可发起现场应急换机')
    }
    const faultyInstance = findInstance(s, faultyLine.instance_id)
    if (faultyInstance.physical_status !== 'in_use') {
      throw new ApiError('LINE_STATE_INVALID', '故障设备当前不是「使用中」状态')
    }
    const spareInstance = findInstance(s, input.spare_instance_id)
    if (spareInstance.instance_id === faultyInstance.instance_id) {
      throw new ApiError('FORM_INVALID', '备用机不能与原故障机相同')
    }
    if (spareInstance.type_id !== faultyInstance.type_id) {
      throw new ApiError('SPEC_INVALID', '应急换机仅限同型号（SPU 一致）备用机')
    }
    if (spareInstance.physical_status !== 'available') {
      throw new ApiError(
        'GATE_AVAILABILITY',
        `备用机 ${spareInstance.asset_code} 当前为「${PHYSICAL_STATUS_LABELS[spareInstance.physical_status]}」，不可出库`,
      )
    }

    const proofIds =
      input.checkout_proof.evidence_ids && input.checkout_proof.evidence_ids.length > 0
        ? [...new Set(input.checkout_proof.evidence_ids)]
        : input.checkout_proof.evidence_id
          ? [input.checkout_proof.evidence_id]
          : []
    const checkoutEvidence = proofIds.map((id) => findEvidence(s, id))
    if (checkoutEvidence.length === 0 && !input.checkout_proof.location_description?.trim()) {
      throw new ApiError('GATE_EVIDENCE_REQUIRED', '备用机出库需总体照片或位置描述（二选一）')
    }
    for (const item of checkoutEvidence) {
      if (item.upload_status !== 'uploaded') {
        throw new ApiError('GATE_EVIDENCE_REQUIRED', '备用机出库照片尚未上传成功')
      }
    }

    const today = currentDemoDate()
    const endDate = faultyLine.planned_end
    if (today > endDate) {
      throw new ApiError('OUT_OF_BOOKING_WINDOW', `原借用周期已于 ${endDate} 结束，请重新提交追加申请`)
    }
    const conflicts = selectionConflicts(s, [spareInstance.instance_id], today, endDate, null)
    if (conflicts.length > 0) {
      throw new ApiError(
        'GATE_CONFLICT',
        `备用机 ${spareInstance.asset_code} 在承继周期 ${today} 至 ${endDate} 内存在预约冲突`,
      )
    }

    const receiveEvidenceIds = [...new Set(input.receive_proof?.evidence_ids ?? [])]
    const receiveEvidence = receiveEvidenceIds.map((id) => findEvidence(s, id))
    for (const item of receiveEvidence) {
      if (item.upload_status !== 'uploaded') {
        throw new ApiError('GATE_EVIDENCE_REQUIRED', '故障机交回照片尚未上传成功')
      }
    }

    const occurredAt = demoNow()
    // 1. Receive faulty device into awaiting_inspection (keeps faulty reservation until inspect).
    faultyLine.line_status = 'awaiting_inspection'
    faultyInstance.physical_status = 'awaiting_inspection'
    const receiveLocation =
      input.receive_proof?.location_description?.trim() || '现场应急换机交回待检区'
    const receiveRecordId = nextId(
      'HND',
      s.handover_records.map((item) => item.record_id),
    )
    s.handover_records.push({
      record_id: receiveRecordId,
      line_id: faultyLine.line_id,
      kind: 'receive',
      operator_id: user.user_id,
      occurred_at: occurredAt,
      location_description: receiveLocation,
      evidence_id: receiveEvidenceIds[0] ?? null,
      evidence_ids: receiveEvidenceIds,
      note: `现场故障应急换机接收：${input.fault_reason.trim()}`,
    })
    for (const item of receiveEvidence) {
      item.target_type = 'handover'
      item.target_id = receiveRecordId
    }

    // 2. Create spare line, reservation, and checkout handover inheriting remaining period.
    const spareLineId = nextId(
      'LINE',
      s.borrow_lines.map((item) => item.line_id),
    )
    s.borrow_lines.push({
      line_id: spareLineId,
      request_id: request.request_id,
      instance_id: spareInstance.instance_id,
      planned_start: today,
      planned_end: endDate,
      line_status: 'checked_out',
      review_result: 'passed',
      lead_confirmation: 'accepted',
      revision: 1,
      previous_instance_id: faultyInstance.instance_id,
      previous_planned_start: faultyLine.planned_start,
      previous_planned_end: faultyLine.planned_end,
      change_reason: `应急换机替代 ${faultyInstance.asset_code}：${input.fault_reason.trim()}`,
      return_id: null,
      created_at: occurredAt,
    })

    const spareReservationId = nextId(
      'RES',
      s.reservations.map((item) => item.reservation_id),
    )
    s.reservations.push({
      reservation_id: spareReservationId,
      line_id: spareLineId,
      instance_id: spareInstance.instance_id,
      start_date: today,
      end_date: endDate,
      reservation_status: 'checked_out',
    })
    spareInstance.physical_status = 'in_use'

    const checkoutRecordId = nextId(
      'HND',
      s.handover_records.map((item) => item.record_id),
    )
    const snapshotIds = s.handover_records.flatMap((record) =>
      (record.accessory_checks ?? []).map((check) => check.snapshot_id),
    )
    const accessoryChecks: AccessoryCheckSnapshot[] = s.accessory_items
      .filter((item) => item.instance_id === spareInstance.instance_id)
      .map((item) => {
        const snapshotId = nextId('ACS', snapshotIds)
        snapshotIds.push(snapshotId)
        return {
          snapshot_id: snapshotId,
          line_id: spareLineId,
          accessory_id: item.accessory_id,
          name: item.name,
          unit: item.unit,
          expected_qty: item.expected_qty,
          actual_qty: item.expected_qty,
          note: '',
        }
      })
    s.handover_records.push({
      record_id: checkoutRecordId,
      line_id: spareLineId,
      kind: 'checkout',
      operator_id: user.user_id,
      occurred_at: occurredAt,
      location_description: input.checkout_proof.location_description?.trim() || null,
      evidence_id: checkoutEvidence[0]?.evidence_id ?? null,
      evidence_ids: checkoutEvidence.map((item) => item.evidence_id),
      note: `应急换机出库（替 ${faultyInstance.asset_code}）`,
      ...(accessoryChecks.length > 0 ? { accessory_checks: accessoryChecks } : {}),
    })
    for (const item of checkoutEvidence) {
      item.target_type = 'handover'
      item.target_id = checkoutRecordId
    }

    const swaps = ensureSwaps(s)
    const swapId = nextId(
      'SWP',
      swaps.map((item) => item.swap_id),
    )
    swaps.push({
      swap_id: swapId,
      project_id: project.project_id,
      faulty_line_id: faultyLine.line_id,
      faulty_instance_id: faultyInstance.instance_id,
      spare_line_id: spareLineId,
      spare_instance_id: spareInstance.instance_id,
      operator_id: user.user_id,
      fault_reason: input.fault_reason.trim(),
      occurred_at: occurredAt,
    })

    appendAudit(
      s,
      user.user_id,
      'emergency_swap',
      'line',
      faultyLine.line_id,
      `应急换机：${faultyInstance.asset_code} 待验收，备用机 ${spareInstance.asset_code} 出库`,
    )

    return {
      swap_id: swapId,
      faulty_line_id: faultyLine.line_id,
      spare_line_id: spareLineId,
      spare_reservation_id: spareReservationId,
    }
  })
}

export async function listDisruptions(
  filter: { status?: DisruptionStatus; project_id?: string } = {},
): Promise<ReservationDisruption[]> {
  return read(() => {
    const user = actor()
    const s = store()
    return ensureDisruptions(s)
      .filter((item) => {
        if (filter.status && item.status !== filter.status) return false
        if (filter.project_id && item.project_id !== filter.project_id) return false
        if (user.system_role === 'equipment_manager') return true
        const project = s.projects.find((p) => p.project_id === item.project_id)
        return project?.equipment_lead_id === user.user_id
      })
      .sort((a, b) => b.created_at.localeCompare(a.created_at))
  })
}

export async function reviewDisruptionRecovery(
  disruptionId: string,
  note?: string,
): Promise<ReservationDisruption> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const disruptions = ensureDisruptions(s)
    const disruption = disruptions.find((item) => item.disruption_id === disruptionId)
    if (!disruption) throw new ApiError('NOT_FOUND', `受阻记录 ${disruptionId} 不存在`)
    if (disruption.status !== 'open') {
      throw new ApiError('LINE_STATE_INVALID', '该受阻记录已处置完毕')
    }
    const instance = findInstance(s, disruption.instance_id)
    if (instance.physical_status !== 'available') {
      throw new ApiError(
        'GATE_AVAILABILITY',
        `${instance.asset_code} 当前为「${PHYSICAL_STATUS_LABELS[instance.physical_status]}」，须先恢复可使用`,
      )
    }
    const line = findLine(s, disruption.line_id)
    const today = currentDemoDate()
    if (today > line.planned_end) {
      throw new ApiError('OUT_OF_BOOKING_WINDOW', '原预约周期已过期，不能复核恢复，请取消原明细')
    }
    const reservation = s.reservations.find((item) => item.reservation_id === disruption.reservation_id)
    if (!reservation || reservation.reservation_status !== 'valid') {
      throw new ApiError('LINE_STATE_INVALID', '原预约已失效或已释放')
    }
    const conflict = s.reservations.some(
      (item) =>
        item.reservation_id !== reservation.reservation_id &&
        item.instance_id === instance.instance_id &&
        item.reservation_status !== 'released' &&
        overlaps(line.planned_start, line.planned_end, item.start_date, item.end_date),
    )
    if (conflict) {
      throw new ApiError('GATE_CONFLICT', '原档期内已有其他有效占用，请协调取消')
    }

    disruption.status = 'recovered'
    disruption.resolved_by = user.user_id
    disruption.resolved_at = demoNow()
    disruption.resolution_note = note?.trim() || '维修完成且复核通过，恢复原预约出库资格'
    for (const item of s.inbox_items) {
      if (
        item.line_id === disruption.line_id &&
        item.kind === 'reservation_disrupted' &&
        item.status === 'pending'
      ) {
        item.status = 'handled'
      }
    }
    appendAudit(
      s,
      user.user_id,
      'review_recovery',
      'line',
      disruption.line_id,
      `${instance.asset_code} 受阻复核放行`,
    )
    return { ...disruption }
  })
}

export async function getAdminOverview(): Promise<AdminOverview> {
  return read(() => {
    requireManager()
    const s = store()
    const today = currentDemoDate()
    const pendingReqs = s.borrow_requests.filter((r) => r.request_status === 'pending_approval')
    const checkoutLines = s.borrow_lines.filter(
      (l) => l.line_status === 'ready_for_checkout' && l.planned_start === today,
    )
    const inspectionLines = s.borrow_lines.filter((l) => l.line_status === 'awaiting_inspection')
    const overdueLines = s.borrow_lines.filter(
      (l) => l.line_status === 'checked_out' && l.planned_end < today,
    )
    const projectOf = (requestId: string): string =>
      s.borrow_requests.find((r) => r.request_id === requestId)?.project_id ?? ''
    return {
      pending_approval_projects: new Set(pendingReqs.map((r) => r.project_id)).size,
      pending_approval_requests: pendingReqs.length,
      checkout_today_projects: new Set(checkoutLines.map((l) => projectOf(l.request_id))).size,
      checkout_today_lines: checkoutLines.length,
      awaiting_inspection_projects: new Set(inspectionLines.map((l) => projectOf(l.request_id)))
        .size,
      awaiting_inspection_lines: inspectionLines.length,
      overdue_return_projects: new Set(overdueLines.map((l) => projectOf(l.request_id))).size,
      overdue_return_lines: overdueLines.length,
      open_disruptions: ensureDisruptions(s).filter((d) => d.status === 'open').length,
      computed_at: demoNow(),
    }
  })
}

export async function listAdminTodos(
  kind: AdminTodoKind,
  cursor?: string,
  limit = 20,
): Promise<AdminTodoPage> {
  return read(() => {
    requireManager()
    const s = store()
    const today = currentDemoDate()
    const items: AdminTodoItem[] = []
    if (kind === 'pending_approval') {
      for (const req of s.borrow_requests.filter((r) => r.request_status === 'pending_approval')) {
        const project = findProject(s, req.project_id)
        const count = s.borrow_lines.filter(
          (l) => l.request_id === req.request_id && l.line_status !== 'cancelled',
        ).length
        items.push({
          project_id: project.project_id,
          project_code: project.project_code,
          project_name: project.name,
          lead_name: userName(s, project.equipment_lead_id),
          item_count: count,
          request_id: req.request_id,
          request_type: req.request_type,
          request_version: req.version,
          earliest_date: project.planned_start,
        })
      }
    } else {
      const grouped = new Map<string, { count: number; earliest: string }>()
      for (const line of s.borrow_lines) {
        const match =
          (kind === 'checkout_today' &&
            line.line_status === 'ready_for_checkout' &&
            line.planned_start === today) ||
          (kind === 'awaiting_inspection' && line.line_status === 'awaiting_inspection') ||
          (kind === 'overdue_return' &&
            line.line_status === 'checked_out' &&
            line.planned_end < today)
        if (!match) continue
        const req = findRequest(s, line.request_id)
        const current = grouped.get(req.project_id)
        const dateKey = kind === 'overdue_return' ? line.planned_end : line.planned_start
        if (current) {
          current.count += 1
          if (dateKey < current.earliest) current.earliest = dateKey
        } else {
          grouped.set(req.project_id, { count: 1, earliest: dateKey })
        }
      }
      for (const [projectId, info] of grouped) {
        const project = findProject(s, projectId)
        items.push({
          project_id: project.project_id,
          project_code: project.project_code,
          project_name: project.name,
          lead_name: userName(s, project.equipment_lead_id),
          item_count: info.count,
          earliest_date: info.earliest,
        })
      }
    }
    const offset = cursor ? Math.max(0, Number.parseInt(cursor, 10) || 0) : 0
    const slice = items.slice(offset, offset + limit)
    const nextCursor = offset + limit < items.length ? String(offset + limit) : null
    return { kind, items: slice, next_cursor: nextCursor, computed_at: demoNow() }
  })
}

