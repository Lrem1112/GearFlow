import { useRouter } from 'vue-router'

import { logout } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { useDataStore } from '@/stores/data'
import { useUiStore } from '@/stores/ui'

/** Shared demo session actions: sign out and restore the seed. */
export function useDemoSession() {
  const auth = useAuthStore()
  const business = useDataStore()
  const ui = useUiStore()
  const router = useRouter()

  async function signOut(): Promise<void> {
    try {
      await logout()
    } finally {
      auth.clearSession()
      await router.replace('/login')
    }
  }

  function resetDemo(): void {
    business.reset()
    ui.reset()
    // Reload so every screen and local component state starts from the seed again.
    window.setTimeout(() => {
      window.location.reload()
    }, 320)
  }

  return { signOut, resetDemo }
}
