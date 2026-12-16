import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { isModuleReal } from '../api/config'
import { type ApiError, isApiError, toApiError } from '../api/errors'
import { getMe } from '../api/http'
import type { SystemRole, User } from '../types/entities'
import { useDataStore } from './data'

const STORAGE_KEY = 'gf.currentUser'

function readStoredUserId(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

/**
 * Session identity. P0 writes the session after api.login(); the shell switcher
 * changes it for demo purposes only. Production would derive the role server-side.
 */
export const useAuthStore = defineStore('auth', () => {
  const data = useDataStore()
  const currentUserId = ref<string | null>(readStoredUserId())
  const sessionUser = ref<User | null>(null)
  const hydrated = ref(false)
  const bootstrapError = ref<ApiError | null>(null)
  let bootstrapPromise: Promise<void> | null = null

  const currentUser = computed<User | null>(() => {
    if (isModuleReal('auth')) {
      return sessionUser.value && sessionUser.value.enabled ? sessionUser.value : null
    }
    if (!currentUserId.value) return null
    const user = data.users.find((item) => item.user_id === currentUserId.value)
    if (!user || !user.enabled) return null
    return user
  })

  const isAuthenticated = computed(() => currentUser.value !== null)
  const role = computed<SystemRole | null>(() => currentUser.value?.system_role ?? null)
  const isAdmin = computed(() => role.value === 'system_admin')
  const isManager = computed(() => role.value === 'equipment_manager')
  const isMember = computed(() => role.value === 'member')
  const accounts = computed(() => data.users)
  const initials = computed(() => currentUser.value?.display_name.slice(0, 1) ?? '未')

  /** Default landing screen per global role (05 A.2). */
  const defaultRoute = computed(() => {
    switch (role.value) {
      case 'system_admin':
        return '/admin/users'
      case 'equipment_manager':
        return '/admin/dashboard'
      case 'member':
        return '/projects'
      default:
        return '/login'
    }
  })

  function persist(): void {
    try {
      if (currentUserId.value) localStorage.setItem(STORAGE_KEY, currentUserId.value)
      else localStorage.removeItem(STORAGE_KEY)
    } catch {
      /* storage unavailable: session stays in memory */
    }
  }

  function setSession(user: User): void {
    sessionUser.value = user
    currentUserId.value = user.user_id
    bootstrapError.value = null
    hydrated.value = true
    if (!isModuleReal('auth')) persist()
  }

  /** Demo-only account switch; refuses disabled accounts instead of faking a session. */
  function switchAccount(userId: string): boolean {
    if (isModuleReal('auth')) return false
    const user = data.users.find((item) => item.user_id === userId)
    if (!user || !user.enabled) return false
    sessionUser.value = user
    currentUserId.value = user.user_id
    persist()
    return true
  }

  function clearSession(): void {
    sessionUser.value = null
    currentUserId.value = null
    bootstrapError.value = null
    persist()
  }

  /** Drop a stored session whose account disappeared or was disabled. */
  function ensureValidSession(): void {
    if (isModuleReal('auth')) return
    if (currentUserId.value && !currentUser.value) {
      currentUserId.value = null
      persist()
    }
  }

  function isUnauthenticatedError(caught: unknown): boolean {
    return isApiError(caught) && (caught.status === 401 || caught.code === 'AUTH_REQUIRED')
  }

  async function bootstrapSession(force = false): Promise<void> {
    if (hydrated.value && !force) return
    if (bootstrapPromise) return bootstrapPromise
    bootstrapPromise = (async () => {
      try {
        if (!isModuleReal('auth')) {
          bootstrapError.value = null
          ensureValidSession()
          return
        }
        try {
          const user = await getMe()
          setSession(user)
        } catch (caught) {
          if (isUnauthenticatedError(caught)) {
            clearSession()
          } else {
            bootstrapError.value = toApiError(caught)
          }
        }
      } finally {
        // hydrated 表示「会话恢复已尝试完成」，失败时同样置 true；
        // 因此失败后的重试必须显式传入 force=true（见 App.vue 的重试按钮）。
        hydrated.value = true
        bootstrapPromise = null
      }
    })()
    return bootstrapPromise
  }

  return {
    currentUserId,
    currentUser,
    hydrated,
    bootstrapError,
    isAuthenticated,
    role,
    isAdmin,
    isManager,
    isMember,
    accounts,
    initials,
    defaultRoute,
    setSession,
    switchAccount,
    clearSession,
    ensureValidSession,
    bootstrapSession,
  }
})
