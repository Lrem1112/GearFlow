<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import type { CSSProperties } from 'vue'

import AppIcon from './AppIcon.vue'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title: string
    description?: string
    side?: 'right' | 'left'
    width?: string
    closeLabel?: string
  }>(),
  { description: '', side: 'right', width: '420px', closeLabel: '关闭' },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'close'): void
}>()

const dialogRef = ref<HTMLDialogElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)
let pointerDownOutside = false

const panelStyle = computed<CSSProperties>(
  () => ({ '--gf-drawer-width': props.width }) as CSSProperties,
)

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
  emit('update:modelValue', false)
  emit('close')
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

// Both pointerdown and pointerup must land outside: a drag that starts inside never closes.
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
  <dialog
    ref="dialogRef"
    class="gf-drawer"
    :class="`gf-drawer--${side}`"
    :aria-label="title"
    @pointerdown="onPointerDown"
    @pointerup="onPointerUp"
    @close="onNativeClose"
  >
    <section ref="panelRef" class="gf-drawer__panel" data-testid="drawer" :style="panelStyle">
      <header class="gf-drawer__head">
        <div class="gf-drawer__heading">
          <h2 class="gf-drawer__title">{{ title }}</h2>
          <p v-if="description" class="gf-drawer__desc">{{ description }}</p>
        </div>
        <button type="button" class="gf-icon-btn" :aria-label="closeLabel" @click="requestClose">
          <AppIcon name="close" :size="18" />
        </button>
      </header>
      <div class="gf-drawer__body">
        <slot />
      </div>
      <footer v-if="$slots.footer" class="gf-drawer__foot">
        <slot name="footer" />
      </footer>
    </section>
  </dialog>
</template>

<style scoped>
.gf-drawer {
  position: fixed;
  inset: 0;
  width: 100%;
  max-width: none;
  height: 100dvh;
  max-height: 100dvh;
  margin: 0;
  padding: 0;
  border: 0;
  background-color: transparent;
  overscroll-behavior: contain;
}

.gf-drawer[open] {
  display: block;
}

.gf-drawer::backdrop {
  background-color: var(--gf-color-scrim);
  overscroll-behavior: contain;
}

.gf-drawer__panel {
  position: absolute;
  top: 0;
  bottom: 0;
  display: flex;
  flex-direction: column;
  width: var(--gf-drawer-width, 420px);
  max-width: 100%;
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-drawer);
}

.gf-drawer--right .gf-drawer__panel {
  right: 0;
  border-left: var(--gf-border-width) solid var(--gf-color-hairline);
  animation: gf-drawer-in 280ms var(--gf-ease-out) both;
}

.gf-drawer--left .gf-drawer__panel {
  left: 0;
  border-right: var(--gf-border-width) solid var(--gf-color-hairline);
  animation: gf-drawer-in-left 280ms var(--gf-ease-out) both;
}

@keyframes gf-drawer-in {
  from {
    opacity: 0.4;
    transform: translateX(32px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
}

@keyframes gf-drawer-in-left {
  from {
    opacity: 0.4;
    transform: translateX(-32px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
}

.gf-drawer__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg) var(--gf-space-xl);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.gf-drawer__heading {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.gf-drawer__title {
  font-size: var(--gf-text-title);
  line-height: var(--gf-leading-title);
  letter-spacing: var(--gf-tracking-title);
}

.gf-drawer__desc {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.gf-drawer__body {
  flex: 1 1 auto;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
  padding: var(--gf-space-lg) var(--gf-space-xl) var(--gf-space-xl);
}

.gf-drawer__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  padding: var(--gf-space-md) var(--gf-space-xl);
  padding-bottom: calc(var(--gf-space-md) + env(safe-area-inset-bottom));
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  background-color: var(--gf-color-surface-soft);
}

@media (max-width: 768px) {
  .gf-drawer__panel {
    width: 100%;
    border-left: 0;
    border-right: 0;
  }

  .gf-drawer__head {
    padding: var(--gf-space-md) var(--gf-space-lg);
  }

  .gf-drawer__body {
    padding: var(--gf-space-md) var(--gf-space-lg) var(--gf-space-lg);
  }

  .gf-drawer__foot {
    padding: var(--gf-space-md) var(--gf-space-lg);
  }
}
</style>
