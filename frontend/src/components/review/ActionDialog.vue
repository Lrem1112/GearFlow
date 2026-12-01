<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'

import AppIcon from '@/components/AppIcon.vue'

/**
 * Confirmation modal shared by P3 and P4. Native <dialog> + showModal() per the project rule:
 * outside-click close is written by hand and the scroll container is locked by hand.
 */
const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title: string
    description?: string
    confirmLabel?: string
    cancelLabel?: string
    tone?: 'primary' | 'danger'
    busy?: boolean
    confirmDisabled?: boolean
  }>(),
  {
    description: '',
    confirmLabel: '确认',
    cancelLabel: '取消',
    tone: 'primary',
    busy: false,
    confirmDisabled: false,
  },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'confirm'): void
}>()

const titleId = useId()
const dialogRef = ref<HTMLDialogElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)
let pointerDownOutside = false

function lockMain(locked: boolean): void {
  const main = document.getElementById('main')
  if (!main) return
  main.classList.toggle('is-locked', locked)
}

function open(): void {
  const dialog = dialogRef.value
  if (!dialog || dialog.open) return
  dialog.showModal()
  lockMain(true)
}

function close(): void {
  const dialog = dialogRef.value
  if (!dialog || !dialog.open) return
  dialog.close()
}

function requestClose(): void {
  if (props.busy) return
  emit('update:modelValue', false)
}

function isOutsidePanel(event: PointerEvent): boolean {
  const panel = panelRef.value
  if (!panel) return false
  const rect = panel.getBoundingClientRect()
  return (
    event.clientX < rect.left ||
    event.clientX > rect.right ||
    event.clientY < rect.top ||
    event.clientY > rect.bottom
  )
}

// Both pointerdown and pointerup must land outside, so a drag that starts inside never closes.
function onPointerDown(event: PointerEvent): void {
  pointerDownOutside = isOutsidePanel(event)
}

function onPointerUp(event: PointerEvent): void {
  const shouldClose = pointerDownOutside && isOutsidePanel(event)
  pointerDownOutside = false
  if (shouldClose) requestClose()
}

function onNativeClose(): void {
  lockMain(false)
  if (props.modelValue) emit('update:modelValue', false)
}

watch(
  () => props.modelValue,
  (value) => {
    if (value) void nextTick(open)
    else close()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  lockMain(false)
  close()
})
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialogRef"
      class="action-dialog"
      :aria-labelledby="titleId"
      @pointerdown="onPointerDown"
      @pointerup="onPointerUp"
      @cancel.prevent="requestClose"
      @close="onNativeClose"
    >
      <section ref="panelRef" class="action-dialog__panel">
        <header class="action-dialog__head">
          <h2 :id="titleId" class="action-dialog__title">{{ title }}</h2>
          <button type="button" class="gf-icon-btn" aria-label="关闭" @click="requestClose">
            <AppIcon name="close" :size="16" />
          </button>
        </header>

        <div class="action-dialog__body">
          <p v-if="description" class="action-dialog__desc">{{ description }}</p>
          <slot />
        </div>

        <footer class="action-dialog__foot">
          <slot name="footer">
            <button type="button" class="gf-btn" :disabled="busy" @click="requestClose">
              {{ cancelLabel }}
            </button>
            <button
              type="button"
              class="gf-btn"
              :class="tone === 'danger' ? 'gf-btn--danger' : 'gf-btn--primary'"
              :disabled="busy || confirmDisabled"
              @click="emit('confirm')"
            >
              {{ busy ? '处理中…' : confirmLabel }}
            </button>
          </slot>
        </footer>
      </section>
    </dialog>
  </Teleport>
</template>

<style scoped>
.action-dialog {
  /* Tailwind preflight zeroes every margin, which kills the UA's `margin: auto`
     centring for modal dialogs. Restore inset + auto margin explicitly. */
  position: fixed;
  inset: 0;
  margin: auto;
  width: min(560px, calc(100vw - 2 * var(--gf-space-lg)));
  max-width: none;
  max-height: calc(100dvh - 2 * var(--gf-space-xl));
  padding: 0;
  border: 0;
  border-radius: var(--gf-radius-md);
  background-color: transparent;
  color: var(--gf-color-ink);
  overscroll-behavior: contain;
}

.action-dialog::backdrop {
  background-color: var(--gf-color-scrim);
}

.action-dialog__panel {
  display: flex;
  flex-direction: column;
  max-height: calc(100dvh - 2 * var(--gf-space-xl));
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-modal);
  overflow: hidden;
}

.action-dialog__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg) var(--gf-space-xl) var(--gf-space-md);
}

.action-dialog__title {
  font-size: var(--gf-text-title);
  line-height: var(--gf-leading-title);
  letter-spacing: var(--gf-tracking-title);
}

.action-dialog__body {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: 0 var(--gf-space-xl) var(--gf-space-lg);
  overflow: auto;
  overscroll-behavior: contain;
}

.action-dialog__desc {
  color: var(--gf-color-ink-secondary);
}

.action-dialog__foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md) var(--gf-space-xl);
  padding-bottom: calc(var(--gf-space-md) + env(safe-area-inset-bottom));
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  background-color: var(--gf-color-surface-soft);
}

@media (max-width: 768px) {
  .action-dialog__head,
  .action-dialog__body,
  .action-dialog__foot {
    padding-left: var(--gf-space-lg);
    padding-right: var(--gf-space-lg);
  }
}
</style>
