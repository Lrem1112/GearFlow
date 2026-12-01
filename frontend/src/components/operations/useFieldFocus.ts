import { ref } from 'vue'
import type { Ref } from 'vue'

const TEXT_INPUT_TYPES = new Set(['text', 'search', 'email', 'number', 'tel', 'url', 'password'])

function isTextField(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  if (target instanceof HTMLTextAreaElement) return true
  if (target instanceof HTMLSelectElement) return true
  if (target instanceof HTMLInputElement) return TEXT_INPUT_TYPES.has(target.type)
  return false
}

/**
 * Tracks whether a text field inside the screen has focus.
 *
 * The narrow-screen action bar is sticky so it stays reachable, but a sticky bar
 * floats above the soft keyboard and hides the field being typed into. Binding
 * it to this flag turns the bar static while typing, which is the only reliable
 * cross-browser fix (position: fixed is out by house rules, and 100vh is wrong).
 */
export function useFieldFocus(): {
  fieldFocused: Ref<boolean>
  onFocusIn: (event: FocusEvent) => void
  onFocusOut: (event: FocusEvent) => void
} {
  const fieldFocused = ref(false)

  function onFocusIn(event: FocusEvent): void {
    if (isTextField(event.target)) fieldFocused.value = true
  }

  function onFocusOut(event: FocusEvent): void {
    if (isTextField(event.target)) fieldFocused.value = false
  }

  return { fieldFocused, onFocusIn, onFocusOut }
}
