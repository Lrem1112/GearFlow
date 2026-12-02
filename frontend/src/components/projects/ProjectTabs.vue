<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import AppIcon from '@/components/AppIcon.vue'

interface TabItem {
  id: string
  label: string
  count?: number
}

const props = withDefaults(
  defineProps<{
    tabs: TabItem[]
    modelValue: string
    idBase?: string
    label?: string
  }>(),
  { idBase: 'gf-tabs', label: '详情分区' },
)

const emit = defineEmits<{ (event: 'update:modelValue', value: string): void }>()

const root = ref<HTMLElement | null>(null)
const canLeft = ref(false)
const canRight = ref(false)
const scrollable = computed(() => canLeft.value || canRight.value)

let observer: ResizeObserver | null = null

function updateScroll(): void {
  const el = root.value
  if (!el) return
  canLeft.value = el.scrollLeft > 1
  canRight.value = el.scrollLeft + el.clientWidth < el.scrollWidth - 1
}

function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  )
}

function scrollTabs(direction: -1 | 1): void {
  const el = root.value
  if (!el) return
  const step = Math.max(140, Math.round(el.clientWidth * 0.7))
  el.scrollBy({
    left: direction * step,
    behavior: prefersReducedMotion() ? 'auto' : 'smooth',
  })
}

/** Selecting a tab (click, keyboard, or route restore) must never leave it half hidden. */
function revealActive(): void {
  const el = root.value
  if (!el) return
  const active = el.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')
  if (!active) return
  const left = active.offsetLeft
  const right = left + active.offsetWidth
  if (left < el.scrollLeft) {
    el.scrollLeft = Math.max(0, left - 8)
  } else if (right > el.scrollLeft + el.clientWidth) {
    el.scrollLeft = right - el.clientWidth + 8
  }
  updateScroll()
}

function select(id: string): void {
  if (id !== props.modelValue) emit('update:modelValue', id)
}

function focusTab(index: number): void {
  const buttons = root.value?.querySelectorAll<HTMLButtonElement>('[role="tab"]')
  buttons?.[index]?.focus()
}

function onKeydown(event: KeyboardEvent, index: number): void {
  const last = props.tabs.length - 1
  let next = -1
  switch (event.key) {
    case 'ArrowRight':
      next = index === last ? 0 : index + 1
      break
    case 'ArrowLeft':
      next = index === 0 ? last : index - 1
      break
    case 'Home':
      next = 0
      break
    case 'End':
      next = last
      break
    default:
      return
  }
  event.preventDefault()
  const tab = props.tabs[next]
  if (!tab) return
  emit('update:modelValue', tab.id)
  void nextTick(() => focusTab(next))
}

function onWindowResize(): void {
  updateScroll()
}

onMounted(() => {
  const el = root.value
  if (!el) return
  el.addEventListener('scroll', updateScroll, { passive: true })
  window.addEventListener('resize', onWindowResize)
  if (typeof ResizeObserver === 'function') {
    observer = new ResizeObserver(updateScroll)
    observer.observe(el)
  }
  void nextTick(() => {
    updateScroll()
    revealActive()
  })
  void document.fonts?.ready.then(updateScroll)
})

onBeforeUnmount(() => {
  observer?.disconnect()
  observer = null
  root.value?.removeEventListener('scroll', updateScroll)
  window.removeEventListener('resize', onWindowResize)
})

watch(
  () => props.modelValue,
  () => void nextTick(revealActive),
)

watch(
  () => props.tabs.length,
  () => void nextTick(updateScroll),
)
</script>

<template>
  <div class="tabs-shell">
    <div ref="root" class="tabs" role="tablist" :aria-label="label">
      <button
        v-for="(tab, index) in tabs"
        :id="`${idBase}-tab-${tab.id}`"
        :key="tab.id"
        type="button"
        role="tab"
        class="tabs__tab"
        :class="{ 'is-active': tab.id === modelValue }"
        :aria-selected="tab.id === modelValue"
        :aria-controls="`${idBase}-panel-${tab.id}`"
        :tabindex="tab.id === modelValue ? 0 : -1"
        @click="select(tab.id)"
        @keydown="onKeydown($event, index)"
      >
        <span>{{ tab.label }}</span>
        <span v-if="tab.count !== undefined" class="tabs__count gf-num">{{ tab.count }}</span>
      </button>
    </div>

    <div v-if="scrollable" class="tabs__nav">
      <button
        type="button"
        class="tabs__nav-btn"
        aria-label="向左滚动标签"
        :disabled="!canLeft"
        @click="scrollTabs(-1)"
      >
        <AppIcon name="chevron-right" :size="16" class="tabs__nav-icon is-flipped" />
      </button>
      <button
        type="button"
        class="tabs__nav-btn"
        aria-label="向右滚动标签"
        :disabled="!canRight"
        @click="scrollTabs(1)"
      >
        <AppIcon name="chevron-right" :size="16" class="tabs__nav-icon" />
      </button>
    </div>
  </div>
</template>

<style scoped>
.tabs-shell {
  display: flex;
  align-items: stretch;
  gap: var(--gf-space-xs);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  min-width: 0;
}

.tabs {
  display: flex;
  flex: 1 1 auto;
  align-items: stretch;
  gap: var(--gf-space-xs);
  min-width: 0;
  overflow-x: auto;
  overscroll-behavior-x: contain;
}

.tabs__tab {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  min-height: var(--gf-table-row-height);
  padding: 0 var(--gf-space-md);
  border: 0;
  background-color: transparent;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-medium);
  white-space: nowrap;
  transition: color var(--gf-duration-fast) var(--gf-ease-out),
    background-color var(--gf-duration-fast) var(--gf-ease-out);
}

.tabs__tab:hover {
  color: var(--gf-color-ink);
  background-color: var(--gf-color-surface-soft);
}

.tabs__tab.is-active {
  color: var(--gf-color-ink);
  box-shadow: inset 0 -2px 0 0 var(--gf-color-primary);
}

.tabs__count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: var(--gf-icon-size-lg);
  height: var(--gf-icon-size-lg);
  padding: 0 var(--gf-space-xs);
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
  font-family: var(--gf-font-mono);
  font-size: var(--gf-text-badge);
  line-height: 1;
}

.tabs__tab.is-active .tabs__count {
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
}

/* Scroll affordance: two 44px targets at the trailing edge. They appear only
   while the tab strip overflows, so wide screens keep the plain underline bar. */
.tabs__nav {
  display: flex;
  flex: none;
  align-items: stretch;
  gap: 2px;
}

.tabs__nav-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--gf-control-height-touch);
  min-width: var(--gf-control-height-touch);
  min-height: var(--gf-control-height-touch);
  padding: 0;
  border: 0;
  border-radius: var(--gf-radius-sm);
  background-color: transparent;
  color: var(--gf-color-ink-secondary);
  transition: background-color var(--gf-duration-fast) var(--gf-ease-out),
    color var(--gf-duration-fast) var(--gf-ease-out);
}

.tabs__nav-btn:hover:not(:disabled) {
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink);
}

.tabs__nav-btn:disabled {
  color: var(--gf-color-ink-muted);
  cursor: default;
}

.tabs__nav-icon.is-flipped {
  transform: rotate(180deg);
}

@media (max-width: 768px) {
  .tabs__tab {
    min-height: var(--gf-control-height-touch);
  }
}
</style>
