import { setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { setApiConfigOverride } from '@/api/config'
import * as http from '@/api/http'
import router from '@/router'
import { pinia } from '@/stores'
import { useAuthStore } from '@/stores/auth'
import type { SystemRole, User } from '@/types/entities'

function makeUser(role: SystemRole, id = `u-${role}`): User {
  return {
    user_id: id,
    account: id,
    display_name: id,
    system_role: role,
    enabled: true,
    last_login_at: null,
  }
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

describe('auth bootstrap resilience & unknown route redirection', () => {
  beforeEach(() => {
    setActivePinia(pinia)
    setApiConfigOverride({ mode: 'real', baseUrl: '/api', enableDemoTools: false })
    http.registerUnauthorizedHandler(null)
    const auth = useAuthStore(pinia)
    auth.clearSession()
    auth.hydrated = false
  })

  afterEach(() => {
    setApiConfigOverride(null)
    http.registerUnauthorizedHandler(null)
    vi.unstubAllGlobals()
    const auth = useAuthStore(pinia)
    auth.clearSession()
    auth.hydrated = false
  })

  it('clears session on 401 AUTH_REQUIRED without setting bootstrapError', async () => {
    const auth = useAuthStore(pinia)
    auth.setSession(makeUser('equipment_manager'))

    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(401, { code: 'AUTH_REQUIRED', message: '未登录' }),
      ),
    )

    await auth.bootstrapSession(true)

    expect(auth.hydrated).toBe(true)
    expect(auth.isAuthenticated).toBe(false)
    expect(auth.currentUser).toBeNull()
    expect(auth.bootstrapError).toBeNull()
  })

  it('preserves session and records bootstrapError on 5xx / network error, then recovers on retry', async () => {
    const auth = useAuthStore(pinia)
    const manager = makeUser('equipment_manager', 'u-mgr')
    auth.setSession(manager)

    let failMode: 'network' | '500' | 'ok' = 'network'
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        if (failMode === 'network') throw new TypeError('Failed to fetch')
        if (failMode === '500') {
          return jsonResponse(500, { code: 'UNKNOWN', message: 'Backend down' })
        }
        return jsonResponse(200, manager)
      }),
    )

    await auth.bootstrapSession(true)
    expect(auth.isAuthenticated).toBe(true)
    expect(auth.currentUser?.user_id).toBe('u-mgr')
    expect(auth.bootstrapError).not.toBeNull()

    failMode = '500'
    await auth.bootstrapSession(true)
    expect(auth.isAuthenticated).toBe(true)
    expect(auth.bootstrapError).toMatchObject({ status: 500 })

    failMode = 'ok'
    await auth.bootstrapSession(true)
    expect(auth.isAuthenticated).toBe(true)
    expect(auth.currentUser?.user_id).toBe('u-mgr')
    expect(auth.bootstrapError).toBeNull()
  })

  it('redirects authenticated roles from unknown paths and root to their defaultRoute after bootstrap', async () => {
    const cases: Array<{ role: SystemRole; expected: string }> = [
      { role: 'member', expected: '/projects' },
      { role: 'equipment_manager', expected: '/admin/dashboard' },
      { role: 'system_admin', expected: '/admin/users' },
    ]

    for (const item of cases) {
      const auth = useAuthStore(pinia)
      auth.clearSession()
      auth.hydrated = false
      const user = makeUser(item.role)
      vi.stubGlobal(
        'fetch',
        vi.fn(async () => jsonResponse(200, user)),
      )

      await router.push('/not-exist-page')
      expect(router.currentRoute.value.path).toBe(item.expected)

      await router.push('/')
      expect(router.currentRoute.value.path).toBe(item.expected)
    }
  })

  it('redirects unauthenticated visitors on unknown paths to /login', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(401, { code: 'AUTH_REQUIRED', message: '未登录' }),
      ),
    )

    await router.push('/not-exist-page')
    expect(router.currentRoute.value.path).toBe('/login')
  })

  it('keeps target protected route when bootstrap fails with 5xx instead of redirecting to /login', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse(500, { code: 'UNKNOWN', message: 'Proxy 500' }),
      ),
    )

    await router.push('/admin/dashboard')
    const auth = useAuthStore(pinia)
    expect(auth.bootstrapError).not.toBeNull()
    expect(router.currentRoute.value.fullPath).toBe('/admin/dashboard')
  })
})
