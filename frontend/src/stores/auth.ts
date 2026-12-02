import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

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

  const currentUser = computed<User | null>(() => {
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
    currentUserId.value = user.user_id
    persist()
  }

  /** Demo-only account switch; refuses disabled accounts instead of faking a session. */
  function switchAccount(userId: string): boolean {
    const user = data.users.find((item) => item.user_id === userId)
    if (!user || !user.enabled) return false
    currentUserId.value = user.user_id
    persist()
    return true
  }

  function clearSession(): void {
    currentUserId.value = null
    persist()
  }

  /** Drop a stored session whose account disappeared or was disabled. */
  function ensureValidSession(): void {
    if (currentUserId.value && !currentUser.value) {
      currentUserId.value = null
      persist()
    }
  }

  return {
    currentUserId,
    currentUser,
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
  }
})
