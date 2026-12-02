/**
 * Chinese-IME safe Enter handling for custom keyboard shortcuts.
 *
 * When a Chinese input method is composing, Enter confirms the candidate list;
 * a naive @keydown.enter handler would fire the shortcut at the same time. Both
 * signals are required: Safari keeps isComposing false for the 229 keydown.
 */
export function isImeComposing(event: KeyboardEvent): boolean {
  return event.isComposing || event.keyCode === 229
}

/** Plain Enter (no Shift) that is not an IME composition commit. */
export function isSubmitEnter(event: KeyboardEvent): boolean {
  if (event.key !== 'Enter' || event.shiftKey) return false
  return !isImeComposing(event)
}

/** Ctrl / Cmd + Enter that is not an IME composition commit. */
export function isCommandEnter(event: KeyboardEvent): boolean {
  if (event.key !== 'Enter' || !(event.ctrlKey || event.metaKey)) return false
  return !isImeComposing(event)
}
