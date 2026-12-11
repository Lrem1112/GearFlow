import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  getApiBaseUrl,
  getApiMode,
  isDemoToolsEnabled,
  isModuleReal,
  setApiConfigOverride,
} from '@/api/config'
import { ApiError } from '@/api/errors'
import * as http from '@/api/http'
import { resetAllIdempotencyKeys } from '@/api/idempotency'

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: {
      'content-type': 'application/json',
      ...headers,
    },
  })
}

describe('api config routing & http protocol client', () => {
  beforeEach(() => {
    setApiConfigOverride({
      mode: 'real',
      baseUrl: '/api',
      enableDemoTools: false,
    })
    resetAllIdempotencyKeys()
    http.registerUnauthorizedHandler(null)
    document.cookie = 'XSRF-TOKEN=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/'
  })

  afterEach(() => {
    setApiConfigOverride(null)
    http.registerUnauthorizedHandler(null)
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('routes mock, real, and hybrid modes per module', () => {
    setApiConfigOverride({ mode: 'mock', baseUrl: '/api/', enableDemoTools: true })
    expect(getApiMode()).toBe('mock')
    expect(isModuleReal('auth')).toBe(false)
    expect(isModuleReal('projects')).toBe(false)
    expect(getApiBaseUrl()).toBe('/api')
    expect(isDemoToolsEnabled()).toBe(true)

    setApiConfigOverride({
      mode: 'hybrid',
      realModules: ['auth', 'files'],
      enableDemoTools: false,
    })
    expect(getApiMode()).toBe('hybrid')
    expect(isModuleReal('auth')).toBe(true)
    expect(isModuleReal('files')).toBe(true)
    expect(isModuleReal('projects')).toBe(false)
    expect(isDemoToolsEnabled()).toBe(false)
  })

  it('primes XSRF-TOKEN before mutating calls and retries once on 403 CSRF_INVALID', async () => {
    let csrfCalls = 0
    const seenTokens: Array<string | null> = []
    let approveCalls = 0

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url === '/api/auth/csrf') {
        csrfCalls += 1
        document.cookie = `XSRF-TOKEN=token-${csrfCalls}; path=/`
        return new Response(null, { status: 204 })
      }
      if (url === '/api/requests/REQ-0004/approve') {
        approveCalls += 1
        const headers = new Headers(init?.headers)
        seenTokens.push(headers.get('X-XSRF-TOKEN'))
        if (approveCalls === 1) {
          return jsonResponse(403, {
            code: 'CSRF_INVALID',
            message: 'CSRF token expired',
            request_id: 'req-csrf-1',
          })
        }
        return jsonResponse(200, { request_id: 'REQ-0004', version: 2 })
      }
      throw new Error(`Unexpected url ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    const result = await http.approveBatch('REQ-0004', 1)
    expect(result).toMatchObject({ request_id: 'REQ-0004', version: 2 })
    expect(csrfCalls).toBe(2)
    expect(approveCalls).toBe(2)
    expect(seenTokens).toEqual(['token-1', 'token-2'])
  })

  it('stops retrying after one 403 CSRF_INVALID retry', async () => {
    document.cookie = 'XSRF-TOKEN=stale-token; path=/'
    let approveCalls = 0

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/auth/csrf') {
        document.cookie = 'XSRF-TOKEN=refreshed-token; path=/'
        return new Response(null, { status: 204 })
      }
      if (url === '/api/requests/REQ-0004/approve') {
        approveCalls += 1
        return jsonResponse(403, { code: 'CSRF_INVALID', message: 'Still invalid' })
      }
      throw new Error(`Unexpected url ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(http.approveBatch('REQ-0004', 1)).rejects.toMatchObject({
      code: 'CSRF_INVALID',
      status: 403,
    })
    expect(approveCalls).toBe(2)
  })

  it('reuses Idempotency-Key across failed retries and rotates after success or version change', async () => {
    document.cookie = 'XSRF-TOKEN=xsrf-ok; path=/'
    const sentKeys: string[] = []
    let attempt = 0

    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      attempt += 1
      const headers = new Headers(init?.headers)
      sentKeys.push(headers.get('Idempotency-Key') ?? '')
      if (attempt === 1) {
        return jsonResponse(500, { code: 'UNKNOWN', message: 'Transient error' })
      }
      return jsonResponse(200, { request_id: 'REQ-0004', version: attempt })
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(http.approveBatch('REQ-0004', 1)).rejects.toBeInstanceOf(ApiError)
    await http.approveBatch('REQ-0004', 1)
    await http.approveBatch('REQ-0004', 2)

    expect(sentKeys[0]).toBeTruthy()
    expect(sentKeys[1]).toBe(sentKeys[0])
    expect(sentKeys[2]).not.toBe(sentKeys[0])
  })

  it('invokes unauthorizedHandler on 401 AUTH_REQUIRED and does not trigger it for /auth/me', async () => {
    const onUnauthorized = vi.fn()
    http.registerUnauthorizedHandler(onUnauthorized)

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        return jsonResponse(401, {
          code: 'AUTH_REQUIRED',
          message: `Auth required for ${url}`,
        })
      }),
    )

    await expect(http.getMe()).rejects.toMatchObject({ code: 'AUTH_REQUIRED', status: 401 })
    expect(onUnauthorized).not.toHaveBeenCalled()

    await expect(http.listProjects()).rejects.toMatchObject({ code: 'AUTH_REQUIRED', status: 401 })
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
  })

  it('preserves requestId, currentVersion, and latestState on 409 CONFLICT_VERSION', async () => {
    document.cookie = 'XSRF-TOKEN=xsrf-ok; path=/'
    const latestState = { request_id: 'REQ-0004', version: 5, request_status: 'approved' }

    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(409, {
          code: 'CONFLICT_VERSION',
          message: 'Version conflict',
          request_id: 'trace-409',
          current_version: 5,
          latest_state: latestState,
        }),
      ),
    )

    let caught: unknown
    try {
      await http.approveBatch('REQ-0004', 1)
    } catch (error) {
      caught = error
    }

    expect(caught).toBeInstanceOf(ApiError)
    const apiErr = caught as ApiError
    expect(apiErr.code).toBe('CONFLICT_VERSION')
    expect(apiErr.status).toBe(409)
    expect(apiErr.requestId).toBe('trace-409')
    expect(apiErr.currentVersion).toBe(5)
    expect(apiErr.latestState).toEqual(latestState)
  })

  it('aborts slow AI suggestion requests with AI_TIMEOUT', async () => {
    vi.useFakeTimers()
    document.cookie = 'XSRF-TOKEN=xsrf-ok; path=/'

    const fetchMock = vi.fn(
      (_input: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => {
            reject(new DOMException('The operation was aborted.', 'AbortError'))
          })
        }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const promise = http.suggest('需要一组双机位人物访谈器材')
    const assertion = expect(promise).rejects.toMatchObject({
      code: 'AI_TIMEOUT',
      status: 504,
    })
    await vi.advanceTimersByTimeAsync(20_100)
    await assertion
  })

  it('validates evidence file size <= 5 MB before calling fetch and uploads valid image via FormData', async () => {
    document.cookie = 'XSRF-TOKEN=xsrf-ok; path=/'
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      expect(init?.body).toBeInstanceOf(FormData)
      const form = init?.body as FormData
      expect(form.get('purpose')).toBe('checkout_overall')
      expect(form.get('file')).toBeInstanceOf(File)
      return jsonResponse(201, {
        evidence_id: 'EVD-9001',
        purpose: 'checkout_overall',
        file_url: '/api/files/EVD-9001',
        upload_status: 'uploaded',
        target_type: null,
        target_id: null,
        uploaded_by: 'u-manager-zhao',
        uploaded_at: '2026-11-18T10:00:00+08:00',
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    const oversized = new File([new Uint8Array(5 * 1024 * 1024 + 1)], 'huge.png', {
      type: 'image/png',
    })
    await expect(
      http.uploadEvidence({ file: oversized, purpose: 'checkout_overall' }),
    ).rejects.toMatchObject({
      code: 'PAYLOAD_TOO_LARGE',
      status: 413,
    })
    expect(fetchMock).not.toHaveBeenCalled()

    const validFile = new File([new Uint8Array([137, 80, 78, 71])], 'ok.png', {
      type: 'image/png',
    })
    const uploaded = await http.uploadEvidence({ file: validFile, purpose: 'checkout_overall' })
    expect(uploaded.evidence_id).toBe('EVD-9001')
    expect(uploaded.file_url).toBe('/api/files/EVD-9001')
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})
