import { onBeforeUnmount, ref } from 'vue'
import type { Ref } from 'vue'

/**
 * Media-query flag for the single-column variant.
 *
 * The dense tables (P9 handover lists) are replaced by cards below 768px so the
 * screen never scrolls sideways; matchMedia keeps the swap in JS rather than
 * rewriting table display values, which would strip the table semantics.
 */
export function useNarrow(query = '(max-width: 767px)'): Ref<boolean> {
  const narrow = ref(false)
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return narrow

  const media = window.matchMedia(query)
  narrow.value = media.matches

  function onChange(event: MediaQueryListEvent): void {
    narrow.value = event.matches
  }

  media.addEventListener('change', onChange)
  onBeforeUnmount(() => media.removeEventListener('change', onChange))
  return narrow
}
