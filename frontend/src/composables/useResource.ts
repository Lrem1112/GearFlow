import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import type { ComputedRef, Ref, ShallowRef } from 'vue'

import { toApiError } from '@/api'
import type { ApiError } from '@/api'
import { useUiStore } from '@/stores/ui'

export interface Resource<T> {
  data: ShallowRef<T | null>
  error: ShallowRef<ApiError | null>
  pending: Ref<boolean>
  /** True only after 300ms of waiting: skeletons must not flash. */
  skeleton: Ref<boolean>
  empty: ComputedRef<boolean>
  ready: ComputedRef<boolean>
  load: () => Promise<void>
  retry: () => Promise<void>
}

interface ResourceOptions<T> {
  immediate?: boolean
  /** Treat a non-empty value as empty (page-level empty state). */
  emptyWhen?: (value: T) => boolean
}

/**
 * Standard screen data loader: 300ms skeleton threshold, ApiError capture,
 * retry that also leaves the demo error/forbidden override.
 */
export function useResource<T>(
  fetcher: () => Promise<T>,
  options: ResourceOptions<T> = {},
): Resource<T> {
  const ui = useUiStore()
  const data = shallowRef<T | null>(null) as ShallowRef<T | null>
  const error = shallowRef<ApiError | null>(null)
  const pending = ref(false)
  const skeleton = ref(false)
  let timer: ReturnType<typeof setTimeout> | null = null
  let requestId = 0

  function clearTimer(): void {
    if (timer !== null) {
      clearTimeout(timer)
      timer = null
    }
  }

  async function load(): Promise<void> {
    const id = ++requestId
    pending.value = true
    error.value = null
    skeleton.value = false
    // The demo loading switch must replace existing content with the skeleton;
    // ordinary reloads keep the old data until the new payload lands.
    if (ui.mode === 'loading') data.value = null
    clearTimer()
    timer = setTimeout(() => {
      if (id === requestId) skeleton.value = true
    }, 300)
    try {
      const value = await fetcher()
      if (id !== requestId) return
      data.value = value
    } catch (caught) {
      if (id !== requestId) return
      // A failed request invalidates the previous payload: screens must never keep
      // rendering stale rows/counters next to an error banner (P1 showed 2/2/1/1
      // in error mode because the old data survived the switch).
      data.value = null
      error.value = toApiError(caught)
    } finally {
      if (id === requestId) {
        pending.value = false
        skeleton.value = false
        clearTimer()
      }
    }
  }

  async function retry(): Promise<void> {
    ui.resetMode()
    await load()
  }

  const empty = computed(() => {
    if (data.value === null) return false
    if (options.emptyWhen) return options.emptyWhen(data.value)
    if (Array.isArray(data.value)) return data.value.length === 0
    return false
  })

  const ready = computed(() => {
    if (ui.mode === 'loading') return skeleton.value
    return !pending.value
  })

  // The demo four-state switch must take effect on the current screen, not only
  // after a navigation: reload the resource whenever the global mode changes.
  watch(
    () => ui.mode,
    () => {
      void load()
    },
  )

  onScopeDispose(() => {
    requestId += 1
    clearTimer()
  })

  if (options.immediate !== false) {
    void load()
  }

  return { data, error, pending, skeleton, empty, ready, load, retry }
}
