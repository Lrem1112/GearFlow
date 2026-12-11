import fs from 'node:fs'
import http from 'node:http'
import { fileURLToPath } from 'node:url'

const SEED_PATH = fileURLToPath(new URL('../../src/mock/seed.example.json', import.meta.url))
const RAW_SEED = JSON.parse(fs.readFileSync(SEED_PATH, 'utf8'))

// Valid 1x1 transparent PNG so <img> loads with naturalWidth === 1 in Chromium.
const TINY_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
  'base64',
)

const PHYSICAL_STATUS_LABELS = {
  available: '可使用',
  in_use: '借出中',
  awaiting_inspection: '待验收',
  under_repair: '维修中',
  retired: '已弃用',
}

function cloneSeed() {
  return JSON.parse(JSON.stringify(RAW_SEED))
}

function parseCookies(header) {
  const result = {}
  if (!header) return result
  for (const part of header.split(';')) {
    const idx = part.indexOf('=')
    if (idx <= 0) continue
    const key = part.slice(0, idx).trim()
    const val = part.slice(idx + 1).trim()
    try {
      result[key] = decodeURIComponent(val)
    } catch {
      result[key] = val
    }
  }
  return result
}

async function readBodyBuffer(req) {
  const chunks = []
  for await (const chunk of req) chunks.push(chunk)
  return Buffer.concat(chunks)
}

function sendJson(res, status, payload, extraHeaders = {}) {
  const body = JSON.stringify(payload)
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    ...extraHeaders,
  })
  res.end(body)
}

function nextId(prefix, existing) {
  let max = 0
  for (const id of existing) {
    const match = /(\d+)$/.exec(id)
    if (match && match[1]) max = Math.max(max, Number(match[1]))
  }
  return `${prefix}-${String(max + 1).padStart(4, '0')}`
}

function overlaps(aStart, aEnd, bStart, bEnd) {
  return aStart <= bEnd && bStart <= aEnd
}

export async function startContractServer() {
  let state = cloneSeed()
  let csrfSeq = 1
  let activeCsrf = 'csrf-initial'
  const sessions = new Map()
  const uploadedFiles = new Map()

  const faults = {
    force401: false,
    csrfInvalidOnce: false,
    conflictOnce: false,
    uploadFailOnce: false,
  }

  const metrics = {
    totalRequests: 0,
    loginPasswordsSeen: [],
    csrfRefreshes: 0,
    idempotencyKeys: [],
    fileUploadsAttempted: 0,
    fileUploadsSucceeded: 0,
    aiRequests: 0,
    conflictsReturned: 0,
  }

  function userName(userId) {
    return state.users.find((u) => u.user_id === userId)?.display_name ?? '未知账号'
  }

  function assetView(instanceId) {
    const instance = state.equipment_instances.find((i) => i.instance_id === instanceId)
    const type = state.equipment_types.find((t) => t.type_id === instance.type_id)
    return {
      ...instance,
      type_name: type.name,
      category_code: type.category_code,
      fixed_category_attributes: type.fixed_category_attributes,
      structured_specs: type.structured_specs ?? null,
      spec_revision: type.spec_revision ?? 1,
    }
  }

  function conflictsForLine(line) {
    const conflicts = []
    for (const reservation of state.reservations) {
      if (reservation.instance_id !== line.instance_id) continue
      if (reservation.reservation_status === 'released') continue
      if (reservation.line_id === line.line_id) continue
      if (!overlaps(line.planned_start, line.planned_end, reservation.start_date, reservation.end_date)) {
        continue
      }
      const otherLine = state.borrow_lines.find((item) => item.line_id === reservation.line_id)
      const otherRequest = otherLine
        ? state.borrow_requests.find((item) => item.request_id === otherLine.request_id)
        : undefined
      const project = otherRequest
        ? state.projects.find((item) => item.project_id === otherRequest.project_id)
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
    return conflicts
  }

  function lineView(line) {
    const req = state.borrow_requests.find((r) => r.request_id === line.request_id)
    const project = state.projects.find((p) => p.project_id === req.project_id)
    const liveRes = state.reservations.find(
      (r) => r.line_id === line.line_id && r.reservation_status !== 'released',
    )
    const accessories = state.accessory_items.filter((a) => a.instance_id === line.instance_id)
    const handovers = state.handover_records
      .filter((h) => h.line_id === line.line_id)
      .map((h) => ({
        record_id: h.record_id,
        kind: h.kind,
        operator_name: userName(h.operator_id),
        occurred_at: h.occurred_at,
        location_description: h.location_description,
        note: h.note ?? null,
        evidence: [],
      }))
    return {
      ...line,
      asset: assetView(line.instance_id),
      lead_name: userName(project.equipment_lead_id),
      conflicts: conflictsForLine(line),
      handovers,
      reservation: liveRes
        ? {
            reservation_id: liveRes.reservation_id,
            start_date: liveRes.start_date,
            end_date: liveRes.end_date,
            reservation_status: liveRes.reservation_status,
          }
        : null,
      return_declaration: null,
      accessories,
      disruption: null,
    }
  }

  function buildBatch(request) {
    const lines = state.borrow_lines
      .filter((l) => l.request_id === request.request_id && l.line_status !== 'cancelled')
      .map(lineView)
    const unreviewed = lines.filter((l) => l.review_result !== 'passed')
    const pendingConf = lines.filter(
      (l) => l.lead_confirmation === 'pending' || l.lead_confirmation === 'rejected',
    )
    const unavailable = lines.filter((l) => l.asset.physical_status !== 'available')
    const conflicted = lines.filter((l) => l.conflicts.length > 0)
    const items = [
      {
        key: 'review',
        label: '本批核查完成',
        ok: unreviewed.length === 0,
        detail:
          unreviewed.length === 0
            ? '全部明细核查通过'
            : `还有 ${unreviewed.length} 件未完成核查：${unreviewed
                .map((l) => l.asset.asset_code)
                .join('、')}`,
      },
      {
        key: 'confirmation',
        label: '调配 / 增补已确认',
        ok: pendingConf.length === 0,
        detail:
          pendingConf.length === 0
            ? '无需负责人确认的变更'
            : `有 ${pendingConf.length} 项调配等待负责人确认`,
      },
      {
        key: 'availability',
        label: '零重叠冲突',
        ok: unavailable.length === 0 && conflicted.length === 0,
        detail:
          unavailable.length > 0
            ? `${unavailable[0].asset.asset_code} 当前为${
                PHYSICAL_STATUS_LABELS[unavailable[0].asset.physical_status] ?? '不可用'
              }`
            : conflicted.length > 0
              ? `${conflicted.length} 件设备档期冲突`
              : '零重叠冲突',
      },
      {
        key: 'version',
        label: '版本一致',
        ok: true,
        detail: `提交时比对清单版本 v${request.version}`,
      },
    ]
    return {
      request,
      lines,
      gate: {
        version: request.version,
        ok: items.every((i) => i.ok) && lines.length > 0,
        items,
      },
      review_done: lines.filter((l) => l.review_result === 'passed').length,
      review_total: lines.length,
      conflict_count: conflicted.length,
    }
  }

  function buildProjectDetail(projectCode) {
    const project = state.projects.find(
      (p) => p.project_code === projectCode || p.project_id === projectCode,
    )
    if (!project) return null
    const members = state.project_members
      .filter((m) => m.project_id === project.project_id)
      .map((m) => {
        const u = state.users.find((c) => c.user_id === m.user_id)
        return {
          ...m,
          display_name: u?.display_name ?? '未知账号',
          system_role: u?.system_role ?? 'member',
        }
      })
    const batches = state.borrow_requests
      .filter((r) => r.project_id === project.project_id)
      .map(buildBatch)
    return {
      project,
      members,
      batches,
      pending_confirmations: 0,
      next_action: null,
    }
  }

  const server = http.createServer(async (req, res) => {
    const fullUrl = new URL(req.url || '/', 'http://127.0.0.1')
    const pathname = fullUrl.pathname
    if (!pathname.startsWith('/api')) {
      sendJson(res, 404, { code: 'NOT_FOUND', message: 'Not an API route' })
      return
    }
    const route = pathname.slice(4) || '/'
    const method = (req.method || 'GET').toUpperCase()
    const cookies = parseCookies(req.headers.cookie)
    metrics.totalRequests += 1

    const idemKey = req.headers['idempotency-key']
    if (typeof idemKey === 'string' && idemKey) {
      metrics.idempotencyKeys.push({ method, route, key: idemKey })
    }

    // 1. CSRF priming
    if (method === 'GET' && route === '/auth/csrf') {
      metrics.csrfRefreshes += 1
      activeCsrf = `csrf-${csrfSeq++}`
      res.writeHead(204, {
        'set-cookie': `XSRF-TOKEN=${activeCsrf}; Path=/; SameSite=Lax`,
      })
      res.end()
      return
    }

    // 2. Login
    if (method === 'POST' && route === '/auth/login') {
      const buf = await readBodyBuffer(req)
      const body = JSON.parse(buf.toString('utf8') || '{}')
      const account = String(body.account ?? '').trim()
      const password = String(body.password ?? '')
      metrics.loginPasswordsSeen.push({ account, hasPassword: password.length > 0 })

      const user = state.users.find((u) => u.user_id === account || u.account === account)
      if (!user || password !== 'demo-pass') {
        sendJson(res, 401, {
          code: 'AUTH_INVALID_ACCOUNT',
          message: '账号或密码不正确',
        })
        return
      }
      if (!user.enabled) {
        sendJson(res, 403, {
          code: 'AUTH_ACCOUNT_DISABLED',
          message: '账号已停用',
        })
        return
      }
      const sid = `sid-${user.user_id}-${Date.now()}`
      sessions.set(sid, user)
      activeCsrf = `csrf-${csrfSeq++}`
      sendJson(res, 200, user, {
        'set-cookie': [
          `GF_SESSION=${sid}; Path=/; HttpOnly; SameSite=Lax`,
          `XSRF-TOKEN=${activeCsrf}; Path=/; SameSite=Lax`,
        ],
      })
      return
    }

    // 3. Logout
    if (method === 'POST' && route === '/auth/logout') {
      if (cookies.GF_SESSION) sessions.delete(cookies.GF_SESSION)
      res.writeHead(204, {
        'set-cookie': 'GF_SESSION=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax',
      })
      res.end()
      return
    }

    // 4. Session check (/auth/me and all protected endpoints)
    const sessionUser = cookies.GF_SESSION ? sessions.get(cookies.GF_SESSION) ?? null : null
    if (!sessionUser || (faults.force401 && route !== '/auth/me')) {
      sendJson(res, 401, {
        code: 'AUTH_REQUIRED',
        message: '登录状态已失效，请重新登录',
      })
      return
    }

    if (method === 'GET' && route === '/auth/me') {
      if (faults.force401) {
        sendJson(res, 401, { code: 'AUTH_REQUIRED', message: '会话已失效' })
        return
      }
      sendJson(res, 200, sessionUser)
      return
    }

    // 5. CSRF enforcement for mutating calls (after auth/login & logout)
    if (['POST', 'PUT', 'DELETE', 'PATCH'].includes(method)) {
      if (faults.csrfInvalidOnce) {
        faults.csrfInvalidOnce = false
        sendJson(res, 403, {
          code: 'CSRF_INVALID',
          message: '安全令牌已过期',
          request_id: 'req-csrf-fault',
        })
        return
      }
      const headerToken = req.headers['x-xsrf-token']
      if (!cookies['XSRF-TOKEN'] || headerToken !== activeCsrf) {
        sendJson(res, 403, {
          code: 'CSRF_INVALID',
          message: 'CSRF token mismatch',
        })
        return
      }
    }

    // 6. Read endpoints
    if (method === 'GET' && route === '/accounts') {
      sendJson(res, 200, state.users)
      return
    }
    if (method === 'GET' && route === '/inbox') {
      const items = state.inbox_items.filter(
        (i) => i.target_user_id === sessionUser.user_id && i.status === 'pending',
      )
      sendJson(res, 200, items)
      return
    }
    if (method === 'GET' && route === '/admin/overview') {
      const pendingReqs = state.borrow_requests.filter((r) => r.request_status === 'pending_approval')
      const awaitingInsp = state.borrow_lines.filter((l) => l.line_status === 'awaiting_inspection')
      sendJson(res, 200, {
        pending_approval_projects: new Set(pendingReqs.map((r) => r.project_id)).size,
        pending_approval_requests: pendingReqs.length,
        checkout_today_projects: 1,
        checkout_today_lines: 2,
        awaiting_inspection_projects: 1,
        awaiting_inspection_lines: awaitingInsp.length,
        overdue_return_projects: 0,
        overdue_return_lines: 0,
        open_disruptions: 0,
        computed_at: '2026-11-18T10:00:00+08:00',
      })
      return
    }
    if (method === 'GET' && route === '/admin/todos') {
      sendJson(res, 200, { items: [], next_cursor: null, total: 0 })
      return
    }
    if (method === 'GET' && route === '/projects') {
      sendJson(res, 200, state.projects)
      return
    }
    if (method === 'GET' && route.startsWith('/projects/')) {
      const parts = route.slice('/projects/'.length).split('/')
      const code = decodeURIComponent(parts[0] || '')
      const detail = buildProjectDetail(code)
      if (!detail) {
        sendJson(res, 404, { code: 'NOT_FOUND', message: '项目不存在' })
        return
      }
      if (parts[1] === 'batches') {
        sendJson(res, 200, detail.batches)
        return
      }
      sendJson(res, 200, detail)
      return
    }
    if (method === 'GET' && route === '/assets') {
      sendJson(
        res,
        200,
        state.equipment_instances.map((i) => assetView(i.instance_id)),
      )
      return
    }
    if (method === 'GET' && route === '/equipment-types') {
      sendJson(res, 200, state.equipment_types)
      return
    }
    if (method === 'GET' && route === '/disruptions') {
      sendJson(res, 200, state.reservation_disruptions ?? [])
      return
    }

    // 7. Review & Batch operations (support 409 CONFLICT_VERSION simulation)
    if (method === 'POST' && /^\/requests\/[^/]+\/batch-review$/.test(route)) {
      const reqId = decodeURIComponent(route.split('/')[2])
      const request = state.borrow_requests.find((r) => r.request_id === reqId)
      if (!request) {
        sendJson(res, 404, { code: 'NOT_FOUND', message: '申请单不存在' })
        return
      }
      const body = JSON.parse((await readBodyBuffer(req)).toString('utf8') || '{}')
      if (faults.conflictOnce || (body.expected_version !== undefined && body.expected_version !== request.version)) {
        faults.conflictOnce = false
        metrics.conflictsReturned += 1
        // Simulate concurrent teammate edit: bump version and review one line on server.
        const firstUnreviewed = state.borrow_lines.find(
          (l) => l.request_id === reqId && l.line_status !== 'cancelled' && l.review_result === 'unreviewed',
        )
        if (firstUnreviewed) firstUnreviewed.review_result = 'passed'
        request.version += 1
        request.note = `${request.note}（已被协同库管更新）`
        const latest = buildBatch(request)
        sendJson(res, 409, {
          code: 'CONFLICT_VERSION',
          message: '清单已被其他库管修改，已同步最新版本',
          request_id: 'req-conflict-409',
          current_version: request.version,
          latest_state: latest,
        })
        return
      }

      const targets = state.borrow_lines.filter(
        (l) =>
          l.request_id === reqId &&
          l.line_status !== 'cancelled' &&
          l.review_result === 'unreviewed',
      )
      for (const line of targets) line.review_result = 'passed'
      sendJson(res, 200, { affected: targets.length })
      return
    }

    // 8. Multipart upload & authenticated file serving
    if (method === 'POST' && route === '/files') {
      metrics.fileUploadsAttempted += 1
      await readBodyBuffer(req)
      if (faults.uploadFailOnce) {
        faults.uploadFailOnce = false
        sendJson(res, 500, {
          code: 'UNKNOWN',
          message: '对象存储暂不可用，请点击重新上传',
        })
        return
      }
      metrics.fileUploadsSucceeded += 1
      const evId = nextId('EVD', [...uploadedFiles.keys()])
      uploadedFiles.set(evId, TINY_PNG)
      sendJson(res, 201, {
        evidence_id: evId,
        purpose: 'handover_general',
        file_url: `/api/files/${evId}`,
        object_reference: '',
        upload_status: 'uploaded',
        target_type: null,
        target_id: null,
        uploaded_by: sessionUser.user_id,
        uploaded_at: '2026-11-18T10:15:00+08:00',
      })
      return
    }

    if (method === 'GET' && route.startsWith('/files/')) {
      const evId = decodeURIComponent(route.slice('/files/'.length))
      const buf = uploadedFiles.get(evId) ?? TINY_PNG
      res.writeHead(200, {
        'content-type': 'image/png',
        'content-length': String(buf.length),
      })
      res.end(buf)
      return
    }

    // 9. AI suggestions (includes an `unknown` item whose one-click adopt MUST be disabled)
    if (method === 'POST' && route === '/ai/suggestions') {
      metrics.aiRequests += 1
      await readBodyBuffer(req)
      sendJson(res, 200, {
        suggestions: [
          {
            suggestion_id: 'SUG-01',
            type_id: 'T-CAM-A7M4',
            type_name: 'Sony A7M4',
            category_code: 'CAM',
            quantity: 1,
            reason: '主机位：全画幅机身，规格已匹配',
            matched: true,
            compatibility: 'match',
          },
          {
            suggestion_id: 'SUG-02',
            type_id: 'T-LEN-CUSTOM',
            type_name: '未知转接镜头套装',
            category_code: 'LEN',
            quantity: 1,
            reason: '台账缺少完整卡口规格，兼容性未知',
            matched: true,
            compatibility: 'unknown',
          },
        ],
        degraded: false,
        degrade_reason: null,
        quota_remaining: 19,
      })
      return
    }

    sendJson(res, 404, { code: 'NOT_FOUND', message: `Unhandled ${method} ${route}` })
  })

  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const address = server.address()
  const port = typeof address === 'object' && address ? address.port : 0

  return {
    server,
    baseUrl: `http://127.0.0.1:${port}`,
    reset() {
      state = cloneSeed()
      faults.force401 = false
      faults.csrfInvalidOnce = false
      faults.conflictOnce = false
      faults.uploadFailOnce = false
    },
    setFault(name, value = true) {
      if (name in faults) faults[name] = value
    },
    getMetrics() {
      return {
        ...metrics,
        loginPasswordsSeen: [...metrics.loginPasswordsSeen],
        idempotencyKeys: [...metrics.idempotencyKeys],
      }
    },
    async close() {
      await new Promise((resolve, reject) => server.close((err) => (err ? reject(err) : resolve())))
    },
  }
}
