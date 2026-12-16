import type {
  AccessoryInput,
  AccessoryItem,
  AdminOverview,
  AdminTodoKind,
  AdminTodoPage,
  AiRequestSettings,
  AmendInspectionInput,
  AssetDetail,
  AssetView,
  Batch,
  BorrowLineView,
  CategorySpecs,
  CheckoutProof,
  CompatibilityResult,
  CreateAccountInput,
  CreateAssetInput,
  CreateProjectInput,
  DisruptionStatus,
  EmergencySwapInput,
  EmergencySwapResult,
  EquipmentInstance,
  EquipmentType,
  Evidence,
  InboxItem,
  InspectionInput,
  InspectionRecord,
  LeadDecision,
  Project,
  ProjectDetail,
  ProjectFilter,
  ReceiveInput,
  ReportInternalDamageInput,
  ReservationDisruption,
  ResubmitRequestInput,
  RetireDeviceInput,
  SubmitProjectApplicationInput,
  SubmitProjectApplicationResult,
  SubmitSupplementInput,
  SuggestResponse,
  UpdateAccountInput,
  UpdatePendingRequestInput,
  UploadEvidenceInput,
  User,
  VideoMode,
} from '../types/entities'
import { getApiBaseUrl } from './config'
import { ApiError } from './errors'
import { clearIdempotencyKey, getOrCreateIdempotencyKey } from './idempotency'

const MAX_EVIDENCE_BYTES = 5 * 1024 * 1024
const AI_TIMEOUT_MS = 20_000
const MUTATING_METHODS = new Set(['POST', 'PUT', 'DELETE', 'PATCH'])

type UnauthorizedHandler = () => void
let unauthorizedHandler: UnauthorizedHandler | null = null

export function registerUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler
}

interface ErrorEnvelope {
  code?: unknown
  message?: unknown
  request_id?: unknown
  current_version?: unknown
  latest_state?: unknown
}

function readCookie(name: string): string | null {
  if (typeof document === 'undefined' || !document.cookie) return null
  const prefix = `${name}=`
  for (const part of document.cookie.split(';')) {
    const trimmed = part.trim()
    if (trimmed.startsWith(prefix)) {
      try {
        return decodeURIComponent(trimmed.slice(prefix.length))
      } catch {
        return trimmed.slice(prefix.length)
      }
    }
  }
  return null
}

function fallbackErrorCode(status: number): string {
  switch (status) {
    case 400:
      return 'FORM_INVALID'
    case 401:
      return 'AUTH_REQUIRED'
    case 403:
      return 'FORBIDDEN'
    case 404:
      return 'NOT_FOUND'
    case 413:
      return 'PAYLOAD_TOO_LARGE'
    case 429:
      return 'AI_QUOTA_EXCEEDED'
    case 504:
      return 'AI_TIMEOUT'
    default:
      return 'UNKNOWN'
  }
}

function fallbackErrorMessage(status: number, code: string): string {
  if (code === 'AUTH_REQUIRED') return '登录状态已失效，请重新登录'
  if (code === 'FORBIDDEN') return '当前账号无权执行该操作'
  if (code === 'CSRF_INVALID') return '安全令牌已过期，请重试'
  if (code === 'PAYLOAD_TOO_LARGE') return '上传图片超过 5 MB 上限'
  if (code === 'AI_QUOTA_EXCEEDED') return '今日 AI 建议额度已用完，请直接手动选择设备'
  if (code === 'AI_TIMEOUT') return 'AI 建议生成超时，请手动选择设备或重试'
  return `请求失败（HTTP ${status}）`
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  let envelope: ErrorEnvelope = {}
  const contentType = res.headers.get('content-type') ?? ''
  if (contentType.includes('application/json')) {
    try {
      const parsed = (await res.json()) as unknown
      if (parsed && typeof parsed === 'object') {
        envelope = parsed as ErrorEnvelope
      }
    } catch {
      /* ignore malformed JSON */
    }
  } else {
    try {
      const text = (await res.text()).trim()
      if (text) envelope.message = text
    } catch {
      /* ignore */
    }
  }

  const code =
    typeof envelope.code === 'string' && envelope.code ? envelope.code : fallbackErrorCode(res.status)
  const message =
    typeof envelope.message === 'string' && envelope.message
      ? envelope.message
      : fallbackErrorMessage(res.status, code)

  return new ApiError(code, message, {
    status: res.status,
    requestId: typeof envelope.request_id === 'string' ? envelope.request_id : undefined,
    currentVersion:
      typeof envelope.current_version === 'number' ? envelope.current_version : undefined,
    latestState: envelope.latest_state,
  })
}

async function primeCsrfToken(baseUrl: string): Promise<void> {
  await fetch(`${baseUrl}/auth/csrf`, {
    method: 'GET',
    credentials: 'include',
  })
}

interface RequestOptions {
  body?: unknown
  formData?: FormData
  query?: Record<string, string | string[] | boolean | number | undefined>
  idempotencyScope?: string
  idempotencyFingerprint?: string
  timeoutMs?: number
  timeoutError?: ApiError
  skipCsrf?: boolean
  skipAuthRedirect?: boolean
}

function buildUrl(
  baseUrl: string,
  path: string,
  query?: Record<string, string | string[] | boolean | number | undefined>,
): string {
  const url = `${baseUrl}${path}`
  if (!query) return url
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined) continue
    if (Array.isArray(value)) {
      for (const item of value) params.append(key, item)
    } else {
      params.set(key, String(value))
    }
  }
  const qs = params.toString()
  return qs ? `${url}?${qs}` : url
}

async function request<T>(
  method: string,
  path: string,
  options: RequestOptions = {},
  retriedCsrf = false,
): Promise<T> {
  const baseUrl = getApiBaseUrl()
  const url = buildUrl(baseUrl, path, options.query)
  const isMutating = MUTATING_METHODS.has(method.toUpperCase())

  if (isMutating && !options.skipCsrf && !readCookie('XSRF-TOKEN')) {
    await primeCsrfToken(baseUrl)
  }

  const headers: Record<string, string> = {
    Accept: 'application/json',
  }

  if (isMutating && !options.skipCsrf) {
    const xsrf = readCookie('XSRF-TOKEN')
    if (xsrf) headers['X-XSRF-TOKEN'] = xsrf
  }

  if (options.idempotencyScope) {
    const fingerprint =
      options.idempotencyFingerprint ??
      JSON.stringify({ method, path, body: options.body ?? null })
    headers['Idempotency-Key'] = getOrCreateIdempotencyKey(options.idempotencyScope, fingerprint)
  }

  let bodyInit: BodyInit | undefined
  if (options.formData) {
    bodyInit = options.formData
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    bodyInit = JSON.stringify(options.body)
  }

  let controller: AbortController | null = null
  let timeoutId: ReturnType<typeof setTimeout> | null = null
  let timedOut = false
  if (options.timeoutMs && options.timeoutMs > 0) {
    controller = new AbortController()
    timeoutId = setTimeout(() => {
      timedOut = true
      controller?.abort()
    }, options.timeoutMs)
  }

  let res: Response
  try {
    res = await fetch(url, {
      method,
      credentials: 'include',
      headers,
      body: bodyInit,
      signal: controller?.signal,
    })
  } catch (caught) {
    if (timeoutId !== null) clearTimeout(timeoutId)
    if (timedOut && options.timeoutError) {
      throw options.timeoutError
    }
    const message = caught instanceof Error ? caught.message : '网络连接失败'
    throw new ApiError('UNKNOWN', `网络请求失败：${message}`)
  }

  if (timeoutId !== null) clearTimeout(timeoutId)

  if (!res.ok) {
    const apiError = await parseErrorResponse(res)

    if (res.status === 403 && apiError.code === 'CSRF_INVALID' && !retriedCsrf && !options.skipCsrf) {
      await primeCsrfToken(baseUrl)
      return request<T>(method, path, options, true)
    }

    if (
      options.idempotencyScope &&
      apiError.code === 'IDEMPOTENCY_CONFLICT'
    ) {
      clearIdempotencyKey(options.idempotencyScope)
    }

    if (
      res.status === 401 &&
      apiError.code === 'AUTH_REQUIRED' &&
      !options.skipAuthRedirect &&
      path !== '/auth/me' &&
      path !== '/auth/login'
    ) {
      unauthorizedHandler?.()
    }

    throw apiError
  }

  if (options.idempotencyScope) {
    clearIdempotencyKey(options.idempotencyScope)
  }

  if (res.status === 204) {
    return undefined as T
  }

  const text = await res.text()
  if (!text) return undefined as T
  return JSON.parse(text) as T
}

/* ------------------------------------------------------------------ *
 * Auth & Accounts
 * ------------------------------------------------------------------ */

export async function getCsrf(): Promise<void> {
  await request<void>('GET', '/auth/csrf', { skipAuthRedirect: true })
}

export async function login(account: string, password = ''): Promise<User> {
  return request<User>('POST', '/auth/login', {
    body: { account, password },
    skipCsrf: true,
    skipAuthRedirect: true,
  })
}

export async function logout(): Promise<void> {
  await request<void>('POST', '/auth/logout', { skipAuthRedirect: true })
}

export async function getMe(): Promise<User> {
  return request<User>('GET', '/auth/me', { skipAuthRedirect: true })
}

export async function listAccounts(): Promise<User[]> {
  return request<User[]>('GET', '/accounts')
}

export async function listSystemAccounts(): Promise<User[]> {
  return request<User[]>('GET', '/admin/users')
}

export async function createAccount(input: CreateAccountInput): Promise<User> {
  return request<User>('POST', '/admin/users', {
    body: input,
    idempotencyScope: `createAccount:${input.account}`,
  })
}

export async function updateAccount(userId: string, input: UpdateAccountInput): Promise<User> {
  return request<User>('PUT', `/admin/users/${encodeURIComponent(userId)}`, {
    body: input,
    idempotencyScope: `updateAccount:${userId}`,
  })
}

/* ------------------------------------------------------------------ *
 * Admin Overview & Inbox
 * ------------------------------------------------------------------ */

export async function getAdminOverview(): Promise<AdminOverview> {
  return request<AdminOverview>('GET', '/admin/overview')
}

export async function listAdminTodos(
  kind: AdminTodoKind,
  cursor?: string,
  limit = 20,
): Promise<AdminTodoPage> {
  return request<AdminTodoPage>('GET', '/admin/todos', {
    query: { kind, cursor, limit },
  })
}

export async function listInbox(): Promise<InboxItem[]> {
  return request<InboxItem[]>('GET', '/inbox')
}

/* ------------------------------------------------------------------ *
 * Projects, Requests & Review
 * ------------------------------------------------------------------ */

export async function listProjects(filter: ProjectFilter = {}): Promise<Project[]> {
  return request<Project[]>('GET', '/projects', {
    query: {
      role: filter.role,
      status: filter.status,
      include_archived: filter.include_archived,
    },
  })
}

export async function getProject(projectCode: string): Promise<ProjectDetail> {
  return request<ProjectDetail>('GET', `/projects/${encodeURIComponent(projectCode)}`)
}

export async function listBatches(projectCode: string): Promise<Batch[]> {
  return request<Batch[]>('GET', `/projects/${encodeURIComponent(projectCode)}/batches`)
}

export async function createProject(input: CreateProjectInput): Promise<Project> {
  return request<Project>('POST', '/projects', {
    body: input,
    idempotencyScope: 'createProject',
  })
}

export async function submitProjectApplication(
  input: SubmitProjectApplicationInput,
): Promise<SubmitProjectApplicationResult> {
  return request<SubmitProjectApplicationResult>(
    'POST',
    `/projects/${encodeURIComponent(input.project_id)}/requests/initial`,
    {
      body: input,
      idempotencyScope: `submitInitial:${input.project_id}`,
    },
  )
}

export async function submitSupplementRequest(
  input: SubmitSupplementInput,
): Promise<SubmitProjectApplicationResult> {
  return request<SubmitProjectApplicationResult>(
    'POST',
    `/projects/${encodeURIComponent(input.project_id)}/requests/supplement`,
    {
      body: input,
      idempotencyScope: `submitSupplement:${input.project_id}`,
    },
  )
}

export async function updatePendingRequest(
  requestId: string,
  input: UpdatePendingRequestInput,
): Promise<Batch> {
  return request<Batch>('PUT', `/requests/${encodeURIComponent(requestId)}`, {
    body: input,
    idempotencyScope: `updatePending:${requestId}`,
  })
}

export async function resubmitRequest(
  requestId: string,
  input: ResubmitRequestInput = {},
): Promise<Batch> {
  return request<Batch>('POST', `/requests/${encodeURIComponent(requestId)}/resubmit`, {
    body: input,
    idempotencyScope: `resubmit:${requestId}`,
  })
}

export async function reopenRequestAsDraft(
  requestId: string,
  expectedVersion = 0,
): Promise<Batch> {
  return request<Batch>('POST', `/requests/${encodeURIComponent(requestId)}/reopen-draft`, {
    body: { expected_version: expectedVersion },
    idempotencyScope: `reopenDraft:${requestId}`,
  })
}

export async function recordReview(lineId: string, expectedRevision = 0): Promise<void> {
  await request<void>('POST', `/lines/${encodeURIComponent(lineId)}/review`, {
    body: { expected_revision: expectedRevision },
    idempotencyScope: `recordReview:${lineId}`,
  })
}

export async function clearReview(lineId: string, expectedRevision = 0): Promise<void> {
  await request<void>('DELETE', `/lines/${encodeURIComponent(lineId)}/review`, {
    query: { expected_revision: expectedRevision },
  })
}

export async function batchReview(
  requestId: string,
  expectedVersion = 0,
): Promise<{ affected: number }> {
  return request<{ affected: number }>(
    'POST',
    `/requests/${encodeURIComponent(requestId)}/batch-review`,
    {
      body: { expected_version: expectedVersion },
      idempotencyScope: `batchReview:${requestId}`,
    },
  )
}

export async function requestChange(
  lineId: string,
  newInstanceId: string,
  expectedRevision = 0,
  reason?: string,
): Promise<BorrowLineView> {
  return request<BorrowLineView>('POST', `/lines/${encodeURIComponent(lineId)}/propose-change`, {
    body: {
      new_instance_id: newInstanceId,
      expected_revision: expectedRevision,
      ...(reason ? { reason } : {}),
    },
    idempotencyScope: `proposeChange:${lineId}`,
  })
}

export async function confirmChange(
  confirmationId: string,
  decision: LeadDecision,
  expectedRevision?: number,
  note?: string,
): Promise<void> {
  await request<void>('POST', `/confirmations/${encodeURIComponent(confirmationId)}/decision`, {
    body: {
      decision,
      ...(expectedRevision !== undefined ? { expected_revision: expectedRevision } : {}),
      ...(note ? { note } : {}),
    },
    idempotencyScope: `confirmChange:${confirmationId}`,
  })
}

export async function approveBatch(requestId: string, expectedVersion: number): Promise<Batch> {
  return request<Batch>('POST', `/requests/${encodeURIComponent(requestId)}/approve`, {
    body: { expected_version: expectedVersion },
    idempotencyScope: `approveBatch:${requestId}`,
  })
}

export async function rejectBatch(
  requestId: string,
  reason: string,
  expectedVersion = 0,
): Promise<Batch> {
  return request<Batch>('POST', `/requests/${encodeURIComponent(requestId)}/reject`, {
    body: { expected_version: expectedVersion, reason },
    idempotencyScope: `rejectBatch:${requestId}`,
  })
}

export async function cancelLine(lineId: string, expectedRevision = 0): Promise<void> {
  await request<void>('POST', `/lines/${encodeURIComponent(lineId)}/cancel`, {
    body: { expected_revision: expectedRevision },
    idempotencyScope: `cancelLine:${lineId}`,
  })
}

export async function markProjectCompleted(projectCode: string): Promise<void> {
  await request<void>('POST', `/projects/${encodeURIComponent(projectCode)}/complete`, {
    idempotencyScope: `completeProject:${projectCode}`,
  })
}

export async function archiveProject(projectCode: string): Promise<void> {
  await request<void>('POST', `/projects/${encodeURIComponent(projectCode)}/archive`, {
    idempotencyScope: `archiveProject:${projectCode}`,
  })
}

/* ------------------------------------------------------------------ *
 * Handover & Inspection
 * ------------------------------------------------------------------ */

export async function checkout(lineIds: string[], proof: CheckoutProof): Promise<void> {
  await request<void>('POST', '/handovers/checkout', {
    body: { line_ids: lineIds, proof },
    idempotencyScope: 'checkout',
  })
}

export async function emergencySwap(input: EmergencySwapInput): Promise<EmergencySwapResult> {
  return request<EmergencySwapResult>('POST', '/handovers/emergency-swap', {
    body: input,
    idempotencyScope: `emergencySwap:${input.faulty_line_id}`,
  })
}

export async function declareReturn(
  projectCode: string,
  lineIds: string[],
  input: ReceiveInput = {},
): Promise<{ return_id: string; count: number; is_early: boolean }> {
  return request<{ return_id: string; count: number; is_early: boolean }>(
    'POST',
    `/projects/${encodeURIComponent(projectCode)}/return-declarations`,
    {
      body: { line_ids: lineIds, input },
      idempotencyScope: `declareReturn:${projectCode}`,
    },
  )
}

export async function receive(lineIds: string[], input: ReceiveInput = {}): Promise<void> {
  await request<void>('POST', '/handovers/receive', {
    body: { line_ids: lineIds, input },
    idempotencyScope: 'receive',
  })
}

export async function recordReturnEvidence(
  lineIds: string[],
  input: ReceiveInput,
): Promise<void> {
  await request<void>('POST', '/handovers/return-evidence', {
    body: { line_ids: lineIds, input },
    idempotencyScope: 'recordReturnEvidence',
  })
}

export async function inspect(lineId: string, result: InspectionInput): Promise<void> {
  await request<void>('POST', `/lines/${encodeURIComponent(lineId)}/inspect`, {
    body: result,
    idempotencyScope: `inspect:${lineId}`,
  })
}

export async function inspectMany(
  lineIds: string[],
  result: InspectionInput,
): Promise<{ done: number; failed: { lineId: string; message: string }[] }> {
  const response = await request<{
    done: number
    failed: Array<{ line_id?: string; lineId?: string; message: string }>
  }>('POST', '/lines/inspect-batch', {
    body: { line_ids: lineIds, result },
    idempotencyScope: 'inspectMany',
  })
  return {
    done: response.done,
    failed: response.failed.map((item) => ({
      lineId: item.line_id ?? item.lineId ?? '',
      message: item.message,
    })),
  }
}

export async function amendInspection(
  inspectionId: string,
  input: AmendInspectionInput,
): Promise<InspectionRecord> {
  return request<InspectionRecord>(
    'POST',
    `/inspections/${encodeURIComponent(inspectionId)}/amend`,
    {
      body: input,
      idempotencyScope: `amendInspection:${inspectionId}`,
    },
  )
}

export async function closeLoss(projectId: string, lineId: string, reason: string): Promise<void> {
  await request<unknown>('POST', `/lines/${encodeURIComponent(lineId)}/loss-closure`, {
    body: { project_id: projectId, reason },
    idempotencyScope: `closeLoss:${lineId}`,
  })
}

export async function confirmLoss(
  lineId: string,
  decision: 'confirmed' | 'rejected',
): Promise<void> {
  await request<void>('POST', `/lines/${encodeURIComponent(lineId)}/loss-confirmation`, {
    body: { decision },
    idempotencyScope: `confirmLoss:${lineId}`,
  })
}

/* ------------------------------------------------------------------ *
 * Assets, Accessories, SPU Specs & Disruptions
 * ------------------------------------------------------------------ */

export async function listAssets(): Promise<AssetView[]> {
  return request<AssetView[]>('GET', '/assets')
}

export async function getAsset(assetCode: string): Promise<AssetDetail> {
  return request<AssetDetail>('GET', `/assets/${encodeURIComponent(assetCode)}`)
}

export async function createAsset(input: CreateAssetInput): Promise<EquipmentInstance> {
  return request<EquipmentInstance>('POST', '/assets', {
    body: input,
    idempotencyScope: `createAsset:${input.asset_code}`,
  })
}

export async function updateAssetBaseline(
  instanceId: string,
  evidenceId: string,
): Promise<AssetDetail> {
  return request<AssetDetail>('PUT', `/assets/${encodeURIComponent(instanceId)}/baseline`, {
    body: { evidence_id: evidenceId },
    idempotencyScope: `updateBaseline:${instanceId}`,
  })
}

export async function reportInternalDamage(
  instanceId: string,
  input: ReportInternalDamageInput,
): Promise<AssetDetail> {
  return request<AssetDetail>(
    'POST',
    `/assets/${encodeURIComponent(instanceId)}/internal-damage`,
    {
      body: input,
      idempotencyScope: `reportInternalDamage:${instanceId}`,
    },
  )
}

export async function completeRepair(
  instanceId: string,
  note: string,
  expectedVersion?: number,
): Promise<void> {
  await request<void>('POST', `/assets/${encodeURIComponent(instanceId)}/complete-repair`, {
    body: {
      note,
      ...(expectedVersion !== undefined ? { expected_version: expectedVersion } : {}),
    },
    idempotencyScope: `completeRepair:${instanceId}`,
  })
}

export async function retireDevice(
  instanceId: string,
  reasonOrInput: string | RetireDeviceInput,
): Promise<void> {
  const body: RetireDeviceInput =
    typeof reasonOrInput === 'string'
      ? { kind: 'obsolete', reason: reasonOrInput }
      : reasonOrInput
  await request<void>('POST', `/assets/${encodeURIComponent(instanceId)}/retire`, {
    body,
    idempotencyScope: `retireDevice:${instanceId}`,
  })
}

export async function upsertAccessory(
  instanceId: string,
  input: AccessoryInput,
  accessoryId?: string,
): Promise<AccessoryItem> {
  if (accessoryId) {
    return request<AccessoryItem>('PUT', `/accessories/${encodeURIComponent(accessoryId)}`, {
      body: input,
      idempotencyScope: `upsertAccessory:${accessoryId}`,
    })
  }
  return request<AccessoryItem>(
    'POST',
    `/assets/${encodeURIComponent(instanceId)}/accessories`,
    {
      body: input,
      idempotencyScope: `createAccessory:${instanceId}`,
    },
  )
}

export async function deleteAccessory(accessoryId: string): Promise<void> {
  await request<void>('DELETE', `/accessories/${encodeURIComponent(accessoryId)}`)
}

export async function listEquipmentTypes(): Promise<EquipmentType[]> {
  return request<EquipmentType[]>('GET', '/equipment-types')
}

export async function updateEquipmentTypeSpecs(
  typeId: string,
  structuredSpecs: CategorySpecs,
  expectedRevision?: number,
): Promise<EquipmentType> {
  return request<EquipmentType>('PUT', `/equipment-types/${encodeURIComponent(typeId)}/specs`, {
    body: {
      structured_specs: structuredSpecs,
      ...(expectedRevision !== undefined ? { expected_revision: expectedRevision } : {}),
    },
    idempotencyScope: `updateSpecs:${typeId}`,
  })
}

export async function checkCompatibility(
  cameraTypeId: string,
  targetTypeId: string,
  requiredVideoMode?: VideoMode,
): Promise<CompatibilityResult> {
  return request<CompatibilityResult>('POST', '/compatibility/check', {
    body: {
      camera_type_id: cameraTypeId,
      target_type_id: targetTypeId,
      ...(requiredVideoMode ? { required_video_mode: requiredVideoMode } : {}),
    },
  })
}

export async function listDisruptions(
  filter: { status?: DisruptionStatus; project_id?: string } = {},
): Promise<ReservationDisruption[]> {
  return request<ReservationDisruption[]>('GET', '/disruptions', {
    query: {
      status: filter.status,
      project_id: filter.project_id,
    },
  })
}

export async function reviewDisruptionRecovery(
  disruptionId: string,
  note?: string,
): Promise<ReservationDisruption> {
  return request<ReservationDisruption>(
    'POST',
    `/disruptions/${encodeURIComponent(disruptionId)}/review-recovery`,
    {
      body: note ? { note } : {},
      idempotencyScope: `reviewRecovery:${disruptionId}`,
    },
  )
}

/* ------------------------------------------------------------------ *
 * Files & AI Suggestions
 * ------------------------------------------------------------------ */

export async function uploadEvidence(input: UploadEvidenceInput): Promise<Evidence> {
  if (!input.file) {
    throw new ApiError('GATE_EVIDENCE_REQUIRED', '请选择或拍摄要上传的图片文件')
  }
  if (input.file.type && !input.file.type.startsWith('image/')) {
    throw new ApiError('FORM_INVALID', '仅支持上传图片格式文件（JPG / PNG / WebP 等）')
  }
  if (input.file.size > MAX_EVIDENCE_BYTES) {
    throw new ApiError('PAYLOAD_TOO_LARGE', '单张图片不能超过 5 MB，请压缩或重新拍摄', {
      status: 413,
    })
  }
  const formData = new FormData()
  formData.append('file', input.file)
  formData.append('purpose', input.purpose)
  return request<Evidence>('POST', '/files', { formData })
}

export async function suggest(
  description: string,
  projectId?: string,
  settings: AiRequestSettings = {},
): Promise<SuggestResponse> {
  return request<SuggestResponse>('POST', '/ai/suggestions', {
    body: {
      description,
      ...(projectId ? { project_id: projectId } : {}),
      ...settings,
    },
    timeoutMs: AI_TIMEOUT_MS,
    timeoutError: new ApiError('AI_TIMEOUT', 'AI 建议生成超时，请手动选择设备或重试', {
      status: 504,
    }),
  })
}
