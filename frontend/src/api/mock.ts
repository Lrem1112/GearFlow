import type {
  AccessoryCheckSnapshot,
  AccessoryItem,
  AssetDetail,
  AssetView,
  AuditAction,
  Batch,
  BatchGate,
  BorrowLine,
  BorrowLineView,
  BorrowRequest,
  CheckoutProof,
  ConflictInfo,
  CreateAccountInput,
  CreateAssetInput,
  EquipmentInstance,
  Evidence,
  GateItem,
  HandoverRecord,
  InboxItem,
  InspectionInput,
  LeadConfirmation,
  LeadDecision,
  LineHandoverView,
  Project,
  ProjectDetail,
  ProjectFilter,
  ProjectMemberView,
  ReceiveInput,
  RequestStatus,
  ReservationView,
  ReturnDeclarationView,
  SubmitProjectApplicationInput,
  SubmitProjectApplicationResult,
  Suggestion,
  UpdateAccountInput,
  UploadEvidenceInput,
  User,
} from '../types/entities'
import { DEMO_TODAY } from '../types/entities'
import type { SeedData } from '../mock/types'
import { useAuthStore } from '../stores/auth'
import { useDataStore } from '../stores/data'
import { useUiStore } from '../stores/ui'
import {
  LINE_STATUS_LABELS,
  PHYSICAL_STATUS_LABELS,
  PROJECT_STATUS_LABELS,
  REQUEST_STATUS_LABELS,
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
  return `${DEMO_TODAY}T${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}+08:00`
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

/** 项目是否仍有在办业务：待审批次，或未终结的借用明细。 */
function projectHasOpenBusiness(s: SeedData, projectId: string): boolean {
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
  // 库管只在项目有在办业务时可读，避免「经办中的项目」放宽成「全部项目可读」。
  if (user.system_role === 'equipment_manager' && projectHasOpenBusiness(s, projectId)) {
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

const OCCUPYING_REQUEST_STATUSES: ReadonlyArray<RequestStatus> = [
  'pending_approval',
  'approved',
  'in_progress',
]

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
 * request whose inclusive [start, end] intersects the candidate interval.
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

export async function login(accountId: string): Promise<User> {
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
    if (!isValidIsoDate(input.planned_start) || !isValidIsoDate(input.planned_end)) {
      throw new ApiError('FORM_INVALID', '档期格式必须为 YYYY-MM-DD')
    }
    if (input.planned_start < DEMO_TODAY) {
      throw new ApiError('FORM_INVALID', '开始日期不能早于今天（' + DEMO_TODAY + '）')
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

export async function recordReview(lineId: string): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const line = findLine(s, lineId)
    const request = findRequest(s, line.request_id)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批批次可以核查')
    }
    if (line.line_status === 'awaiting_confirmation') {
      throw new ApiError('GATE_CONFIRMATION_PENDING', '该明细等待负责人确认，暂不能核查')
    }
    if (line.review_result === 'passed') {
      throw new ApiError('LINE_STATE_INVALID', '该明细已核查通过')
    }
    line.review_result = 'passed'
    appendAudit(s, user.user_id, 'record_review', 'line', line.line_id, `${line.instance_id} 核查通过`)
  })
}

/** Extension: P3 「取消核查」; only the review flag is reset. */
export async function clearReview(lineId: string): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const line = findLine(s, lineId)
    const request = findRequest(s, line.request_id)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批批次可以取消核查')
    }
    line.review_result = 'unreviewed'
    appendAudit(s, user.user_id, 'record_review', 'line', line.line_id, `${line.instance_id} 取消核查`)
  })
}

export async function batchReview(batchId: string): Promise<{ affected: number }> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const request = findRequest(s, batchId)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批批次可以批量核查')
    }
    const targets = s.borrow_lines.filter(
      (line) =>
        line.request_id === batchId &&
        line.line_status !== 'cancelled' &&
        line.review_result === 'unreviewed' &&
        line.lead_confirmation === 'not_applicable',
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

export async function approveBatch(batchId: string, version: number): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const request = findRequest(s, batchId)
    const project = projectOfRequest(s, batchId)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError(
        'BATCH_STATE_INVALID',
        `该申请当前为「${REQUEST_STATUS_LABELS[request.request_status]}」，不能批准`,
      )
    }
    if (request.version !== version) {
      throw new ApiError('CONFLICT_VERSION', '清单已变更，请重新核查')
    }
    if (project.equipment_lead_id === user.user_id) {
      throw new ApiError('FORBIDDEN', '你是本项目设备负责人，不能审批本项目')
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
    for (const line of s.borrow_lines.filter(
      (item) => item.request_id === batchId && item.line_status !== 'cancelled',
    )) {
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
  })
}

export async function rejectBatch(batchId: string, reason: string): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const request = findRequest(s, batchId)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批批次可以驳回')
    }
    if (!reason.trim()) {
      throw new ApiError('REASON_REQUIRED', '驳回必须填写理由')
    }
    request.request_status = 'rejected'
    request.reject_reason = reason.trim()
    request.decided_at = demoNow()
    request.version += 1
    for (const line of s.borrow_lines.filter(
      (item) => item.request_id === batchId && item.line_status !== 'cancelled',
    )) {
      line.line_status = 'rejected'
    }
    appendAudit(s, user.user_id, 'reject', 'request', request.request_id, reason.trim())
  })
}

export async function requestChange(lineId: string, newInstanceId: string): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const line = findLine(s, lineId)
    const request = findRequest(s, line.request_id)
    const project = projectOfRequest(s, line.request_id)
    if (request.request_status !== 'pending_approval') {
      throw new ApiError('BATCH_STATE_INVALID', '只有待审批批次可以调配实例')
    }
    if (line.instance_id === newInstanceId) {
      throw new ApiError('LINE_STATE_INVALID', '新实例与当前实例相同')
    }
    const instance = findInstance(s, newInstanceId)
    if (instance.physical_status !== 'available') {
      throw new ApiError(
        'GATE_AVAILABILITY',
        `${instance.asset_code} 当前为「${PHYSICAL_STATUS_LABELS[instance.physical_status]}」，暂不可借用`,
      )
    }
    const fromCode = line.instance_id
    line.previous_instance_id = fromCode
    line.instance_id = newInstanceId
    line.revision += 1
    line.review_result = 'unreviewed'
    line.lead_confirmation = 'pending'
    line.line_status = 'awaiting_confirmation'
    line.change_reason = `原 ${fromCode} 不可用，管理员调配 ${newInstanceId}`
    request.version += 1

    const existing = s.inbox_items.find(
      (item) => item.line_id === line.line_id && item.status === 'pending',
    )
    if (existing) {
      existing.summary = `${newInstanceId} 调配待你确认`
      existing.detail = `原 ${fromCode} 调配为 ${newInstanceId}，档期 ${line.planned_start} 至 ${line.planned_end}。`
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
        asset_code: newInstanceId,
        summary: `${newInstanceId} 调配待你确认`,
        detail: `原 ${fromCode} 调配为 ${newInstanceId}，档期 ${line.planned_start} 至 ${line.planned_end}。`,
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
      `${fromCode} → ${newInstanceId}，等待负责人确认`,
    )
  })
}

export async function confirmChange(
  confirmationId: string,
  decision: LeadDecision,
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
      throw new ApiError('BATCH_STATE_INVALID', '该申请已不在待审批状态')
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
      note: decision === 'accepted' ? '负责人接受调配' : '负责人拒绝调配',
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

export async function cancelLine(lineId: string): Promise<void> {
  return write(() => {
    const user = actor()
    const s = store()
    const line = findLine(s, lineId)
    const request = findRequest(s, line.request_id)
    const project = projectOfRequest(s, line.request_id)
    if (user.system_role !== 'equipment_manager' && project.equipment_lead_id !== user.user_id) {
      throw new ApiError('FORBIDDEN', '仅设备库管理员或本项目负责人可以取消预约明细')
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
    line.line_status = 'cancelled'
    releaseReservation(s, line.line_id)
    maybeCompleteRequest(s, request)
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
        throw new ApiError(
          'LINE_STATE_INVALID',
          `${line.instance_id} 当前为「${LINE_STATUS_LABELS[line.line_status]}」，不能出库`,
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
    const evidenceIds = input.evidence_ids ?? []
    const locationDescription = input.location_description?.trim() || null
    const lines = lineIds.map((lineId) => findLine(s, lineId))
    for (const line of lines) {
      if (line.line_status !== 'checked_out') {
        throw new ApiError('LINE_STATE_INVALID', `${line.instance_id} 当前不是已出库状态`)
      }
    }
    for (const line of lines) {
      const instance = findInstance(s, line.instance_id)
      // The lead's declaration already carries the batch location/photo; the
      // warehouse only confirms receipt instead of re-typing it.
      const declaration = line.return_id
        ? s.return_declarations.find((item) => item.return_id === line.return_id)
        : null
      const lineLocation = locationDescription ?? declaration?.location_description ?? null
      const lineEvidence =
        evidenceIds.length > 0 ? evidenceIds : (declaration?.evidence_ids ?? [])
      if (!lineLocation && lineEvidence.length === 0) {
        throw new ApiError(
          'GATE_EVIDENCE_REQUIRED',
          `${instance.asset_code} 缺少归还地点或照片：签收前请补一个归还地点`,
        )
      }
      line.line_status = 'awaiting_inspection'
      instance.physical_status = 'awaiting_inspection'
      s.handover_records.push({
        record_id: nextId(
          'HND',
          s.handover_records.map((item) => item.record_id),
        ),
        line_id: line.line_id,
        kind: 'receive',
        operator_id: user.user_id,
        occurred_at: demoNow(),
        location_description: lineLocation,
        evidence_id: lineEvidence[0] ?? null,
        evidence_ids: lineEvidence,
      })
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
    const evidenceIds = input.evidence_ids ?? []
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
    let touched = 0
    for (const lineId of lineIds) {
      const record = s.handover_records.find(
        (item) => item.line_id === lineId && item.kind === 'receive',
      )
      if (!record) continue
      record.evidence_ids = evidenceIds
      record.evidence_id = evidenceIds[0] ?? null
      record.location_description = location
      touched += 1
    }
    if (touched === 0) throw new ApiError('NOT_FOUND', '没有可补录的归还交接记录')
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
    appendAudit(s, user.user_id, "inspect", "asset", instanceId, "维修完成，转可使用")
  })
}

export async function retireDevice(instanceId: string, reason: string): Promise<void> {
  return write(() => {
    const user = requireManager()
    const s = store()
    const instance = findInstance(s, instanceId)
    if (!reason.trim()) throw new ApiError("REASON_REQUIRED", "请写明弃用原因")
    if (instance.physical_status === "retired") {
      throw new ApiError("LINE_STATE_INVALID", "该设备已经弃用")
    }
    if (instance.physical_status === "in_use" || instance.physical_status === "awaiting_inspection") {
      throw new ApiError("LINE_STATE_INVALID", "设备在借或待验收，不能直接弃用")
    }
    instance.physical_status = "retired"
    appendAudit(s, user.user_id, "archive", "asset", instanceId, `弃用：${reason.trim()}`)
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

/** Extension: P6 「重开原单」; same REQ, lines reset to 待核查. */
export async function resubmitRequest(requestId: string): Promise<void> {
  return write(() => {
    const user = actor()
    const s = store()
    const request = findRequest(s, requestId)
    const project = findProject(s, request.project_id)
    requireProjectLead(project, user)
    if (request.request_status !== 'rejected') {
      throw new ApiError('BATCH_STATE_INVALID', '只有已驳回的申请可以重开原单')
    }
    if (project.project_status === 'archived') {
      throw new ApiError('PROJECT_STATE_INVALID', '项目已归档，不能重开申请')
    }
    request.request_status = 'pending_approval'
    request.submitted_at = demoNow()
    request.decided_at = null
    request.version += 1
    for (const line of s.borrow_lines.filter((item) => item.request_id === requestId)) {
      line.line_status = 'pending_review'
      line.review_result = 'unreviewed'
      line.lead_confirmation = 'not_applicable'
      line.revision += 1
    }
    if (request.request_type === 'initial') {
      project.project_status = 'pending_approval'
    }
    appendAudit(s, user.user_id, 'resubmit', 'request', request.request_id, '重开原单，明细重置为待核查')
  })
}

/** Rejected batch → draft, so the lead can edit it in P7 before resubmitting. */
export async function reopenRequestAsDraft(requestId: string): Promise<void> {
  return write(() => {
    const user = actor()
    const s = store()
    const request = findRequest(s, requestId)
    const project = findProject(s, request.project_id)
    requireProjectLead(project, user)
    if (request.request_status !== 'rejected') {
      throw new ApiError('BATCH_STATE_INVALID', '只有已驳回的申请可以转为草稿')
    }
    if (project.project_status === 'archived') {
      throw new ApiError('PROJECT_STATE_INVALID', '项目已归档，不能修改申请')
    }
    if (request.request_type !== 'initial') {
      throw new ApiError('BATCH_STATE_INVALID', '追加申请暂不支持修改后重提，请重开原单')
    }
    request.request_status = 'draft'
    request.decided_at = null
    project.project_status = 'draft'
    for (const line of s.borrow_lines.filter((item) => item.request_id === requestId)) {
      line.line_status = 'pending_review'
      line.review_result = 'unreviewed'
      line.lead_confirmation = 'not_applicable'
      line.revision += 1
    }
    appendAudit(s, user.user_id, 'reopen_draft', 'request', request.request_id, '驳回后转草稿，等待修改')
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
      instance_id: nextId('INS', s.equipment_instances.map((item) => item.instance_id)),
      asset_code: assetCode,
      type_id: type.type_id,
      physical_status: 'available',
      storage_location: storage,
      condition: input.condition.trim() || '九成新',
      serial_number: input.serial_number.trim(),
      commissioned_at: DEMO_TODAY,
      note: input.note.trim(),
    }
    s.equipment_instances.push(instance)
    appendAudit(
      s,
      user.user_id,
      'create_asset',
      'instance',
      instance.instance_id,
      '添加新设备 ' + assetCode,
    )
    return instance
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

export async function getAsset(code: string): Promise<AssetDetail> {
  return read(() => {
    actor()
    const s = store()
    const instance = s.equipment_instances.find((item) => item.asset_code === code)
    if (!instance) throw new ApiError('NOT_FOUND', `设备 ${code} 不存在`)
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
        .sort((a, b) => b.inspected_at.localeCompare(a.inspected_at))
        .map((item) => ({
          ...item,
          inspector_name: userName(s, item.inspector_id),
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
              s.damage_records.some(
                (damage) =>
                  damage.damage_id === item.target_id &&
                  s.inspection_records.some(
                    (inspection) =>
                      inspection.inspection_id === damage.inspection_id &&
                      lineIds.includes(inspection.line_id),
                  ),
              )) ||
            // Intact-return photos bind straight to the inspection record.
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
    }
  })
}

export async function uploadEvidence(input: UploadEvidenceInput): Promise<Evidence> {
  return write(() => {
    actor()
    const s = store()
    if (!input.object_reference.trim()) {
      throw new ApiError('GATE_EVIDENCE_REQUIRED', '请选择照片或填写文件引用')
    }
    const evidence: Evidence = {
      evidence_id: nextId(
        'EV',
        s.evidence.map((item) => item.evidence_id),
      ),
      purpose: input.purpose,
      upload_status: 'uploaded',
      object_reference: input.object_reference.trim(),
      target_type: null,
      target_id: null,
      uploaded_at: demoNow(),
    }
    s.evidence.push(evidence)
    return { ...evidence }
  })
}

export async function suggest(description: string): Promise<Suggestion[]> {
  return read(() => {
    actor()
    const s = store()
    const text = description.trim().toLowerCase()
    if (text.length < 4) return []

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

    return picks.map((pick, index) => {
      const type = s.equipment_types.find((item) => item.type_id === pick.typeId)
      return {
        suggestion_id: `SUG-${String(index + 1).padStart(2, '0')}`,
        type_id: pick.typeId,
        type_name: type?.name ?? pick.typeId,
        category_code: type?.category_code ?? 'CAM',
        quantity: pick.quantity,
        reason: pick.reason,
        matched: Boolean(type),
      }
    })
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

/** Extension: P10 create command. New accounts start enabled and have never logged in. */
export async function createAccount(input: CreateAccountInput): Promise<User> {
  return write(() => {
    const admin = requireSystemAdmin()
    const s = store()
    const account = normalizeAccount(input.account)
    ensureAccountAvailable(s, account)
    const displayName = input.display_name.trim()
    if (!displayName) throw new ApiError('FORM_INVALID', '请填写姓名')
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

