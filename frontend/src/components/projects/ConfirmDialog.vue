<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'

import AppIcon from '@/components/AppIcon.vue'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    description?: string
    impact?: string
    note?: string
    confirmLabel?: string
    cancelLabel?: string
    tone?: 'primary' | 'danger'
    busy?: boolean
  }>(),
  {
    description: '',
    impact: '',
    note: '',
    confirmLabel: '确认',
    cancelLabel: '取消',
    tone: 'primary',
    busy: false,
  },
)

const emit = defineEmits<{
  (event: 'update:open', value: boolean): void
  (event: 'confirm'): void
  (event: 'cancel'): void
}>()

const dialogRef = ref<HTMLDialogElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)
const cancelRef = ref<HTMLButtonElement | null>(null)
let pointerDownOutside = false

function lockMain(locked: boolean): void {
  const main = document.getElementById('main')
  if (!main) return
  main.classList.toggle('is-locked', locked)
}

function show(): void {
  const dialog = dialogRef.value
  if (!dialog || dialog.open) return
  dialog.showModal()
  lockMain(true)
  void nextTick(() => cancelRef.value?.focus())
}

function close(): void {
  const dialog = dialogRef.value
  if (!dialog || !dialog.open) return
  dialog.close()
}

function requestClose(): void {
  emit('update:open', false)
  emit('cancel')
}

function onCancel(event: Event): void {
  event.preventDefault()
  requestClose()
}

function onNativeClose(): void {
  lockMain(false)
  if (props.open) emit('update:open', false)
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

function onPointerDown(event: PointerEvent): void {
  pointerDownOutside = isOutsidePanel(event)
}

function onPointerUp(event: PointerEvent): void {
  const shouldClose = pointerDownOutside && isOutsidePanel(event)
  pointerDownOutside = false
  if (shouldClose) requestClose()
}

watch(
  () => props.open,
  (value) => {
    if (value) void nextTick(show)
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
  <dialog
    ref="dialogRef"
    class="confirm"
    :aria-label="title"
    @cancel="onCancel"
    @close="onNativeClose"
    @pointerdown="onPointerDown"
    @pointerup="onPointerUp"
  >
    <section ref="panelRef" class="confirm__panel">
      <header class="confirm__head">
        <span class="confirm__icon" :class="`is-${tone}`" aria-hidden="true">
          <AppIcon :name="tone === 'danger' ? 'alert' : 'info'" :size="18" />
        </span>
        <div class="confirm__heading">
          <h2 class="confirm__title">{{ title }}</h2>
          <p v-if="description" class="confirm__desc">{{ description }}</p>
        </div>
      </header>

      <p v-if="impact" class="confirm__impact">{{ impact }}</p>
      <p v-if="note" class="confirm__note">{{ note }}</p>

      <footer class="confirm__foot">
        <button
          ref="cancelRef"
          type="button"
          class="gf-btn"
          :disabled="busy"
          @click="requestClose"
        >
          {{ cancelLabel }}
        </button>
        <button
          type="button"
          class="gf-btn"
          :class="tone === 'danger' ? 'gf-btn--danger' : 'gf-btn--primary'"
          :disabled="busy"
          @click="emit('confirm')"
        >
          {{ busy ? '处理中…' : confirmLabel }}
        </button>
      </footer>
    </section>
  </dialog>
</template>

<style scoped>
.confirm {
  position: fixed;
  inset: 0;
  width: 100%;
  max-width: none;
  height: 100dvh;
  max-height: 100dvh;
  margin: 0;
  padding: var(--gf-space-lg);
  border: 0;
  background-color: transparent;
  overflow: auto;
}

.confirm[open] {
  display: flex;
  align-items: center;
  justify-content: center;
}

.confirm::backdrop {
  background-color: var(--gf-color-scrim);
}

.confirm__panel {
  width: 100%;
  max-width: 460px;
  margin: auto;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-modal);
  animation: gf-confirm-in var(--gf-duration-base) var(--gf-ease-out) both;
}

@keyframes gf-confirm-in {
  from {
    opacity: 0.4;
    transform: translateY(8px) scale(0.99);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

.confirm__head {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg) var(--gf-space-lg) var(--gf-space-md);
}

.confirm__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--gf-control-height);
  height: var(--gf-control-height);
  flex: none;
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-info-bg);
  color: var(--gf-color-info);
}

.confirm__icon.is-danger {
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.confirm__heading {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.confirm__title {
  font-size: var(--gf-text-title);
  line-height: var(--gf-leading-title);
  letter-spacing: var(--gf-tracking-title);
}

.confirm__desc {
  color: var(--gf-color-ink-secondary);
}

.confirm__impact,
.confirm__note {
  margin: 0 var(--gf-space-lg) var(--gf-space-md);
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
  overflow-wrap: anywhere;
}

.confirm__note {
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  background-color: var(--gf-color-surface);
  font-size: var(--gf-text-micro);
}

.confirm__foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md) var(--gf-space-lg)
    calc(var(--gf-space-md) + env(safe-area-inset-bottom));
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

@media (max-width: 480px) {
  .confirm {
    padding: var(--gf-space-md);
    align-items: flex-end;
  }

  .confirm[open] {
    align-items: flex-end;
  }

  .confirm__foot .gf-btn {
    flex: 1 1 auto;
  }
}
</style>
