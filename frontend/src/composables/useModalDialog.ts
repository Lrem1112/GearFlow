import { nextTick, onBeforeUnmount, watch } from 'vue'
import type { Ref } from 'vue'

let mainLockCount = 0

function setMainLocked(locked: boolean): void {
  if (typeof document === 'undefined') return
  const main = document.getElementById('main')
  if (!main) return
  main.classList.toggle('is-locked', locked)
}

export interface UseModalDialogOptions {
  dialogRef: Ref<HTMLDialogElement | null>
  panelRef: Ref<HTMLElement | null>
  isOpen: () => boolean
  busy?: () => boolean
  onRequestClose: () => void
  onAfterOpen?: () => void
}

/**
 * Shared native `<dialog>` lifecycle + ref-counted `#main.is-locked` scroll lock
 * + outside-click drag guard (both pointerdown and pointerup must land outside).
 */
export function useModalDialog(options: UseModalDialogOptions) {
  let pointerDownOutside = false
  let holdsLock = false

  function acquireLock(): void {
    if (holdsLock) return
    holdsLock = true
    mainLockCount += 1
    setMainLocked(true)
  }

  function releaseLock(): void {
    if (!holdsLock) return
    holdsLock = false
    mainLockCount = Math.max(0, mainLockCount - 1)
    if (mainLockCount === 0) setMainLocked(false)
  }

  function openDialog(): void {
    const dialog = options.dialogRef.value
    if (!dialog || dialog.open) return
    dialog.showModal()
    acquireLock()
    if (options.onAfterOpen) {
      void nextTick(() => {
        options.onAfterOpen?.()
      })
    }
  }

  function closeDialog(): void {
    const dialog = options.dialogRef.value
    if (!dialog || !dialog.open) return
    dialog.close()
  }

  function requestClose(): void {
    if (options.busy?.()) return
    options.onRequestClose()
  }

  function isOutsidePanel(event: PointerEvent): boolean {
    const panel = options.panelRef.value
    if (!panel) return false
    const rect = panel.getBoundingClientRect()
    return (
      event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom
    )
  }

  function onPointerDown(event: PointerEvent): void {
    pointerDownOutside = isOutsidePanel(event)
  }

  function onPointerUp(event: PointerEvent): void {
    const shouldClose = pointerDownOutside && isOutsidePanel(event)
    pointerDownOutside = false
    if (shouldClose) requestClose()
  }

  function onCancel(event: Event): void {
    event.preventDefault()
    requestClose()
  }

  function onNativeClose(): void {
    releaseLock()
    if (options.isOpen()) options.onRequestClose()
  }

  watch(
    options.isOpen,
    (value) => {
      if (value) void nextTick(openDialog)
      else closeDialog()
    },
    { immediate: true },
  )

  onBeforeUnmount(() => {
    releaseLock()
    closeDialog()
  })

  return {
    requestClose,
    onPointerDown,
    onPointerUp,
    onCancel,
    onNativeClose,
  }
}
