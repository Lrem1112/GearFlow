<script setup lang="ts">
import { nextTick, ref } from 'vue'
import type { ComponentPublicInstance } from 'vue'

/**
 * Hand-rolled tablist: roving tabindex + arrow keys + a border underline.
 *
 * No tab component from a UI kit: the underline is a 2px border-bottom that
 * belongs to the CineWarm palette, and the roving tabindex keeps the whole
 * tablist to a single tab stop (WAI-ARIA tabs pattern, automatic activation).
 *
 * The parent owns the panel: give it idBase and render
 *   <section :id="idBase + '-panel-' + id" role="tabpanel" :aria-labelledby="idBase + '-tab-' + id">
 */
const props = defineProps<{
  modelValue: string
  tabs: Array<{ id: string; label: string; count?: number }>
  label: string
  idBase: string
}>()

const emit = defineEmits<{ (event: 'update:modelValue', value: string): void }>()

const buttons = ref<HTMLButtonElement[]>([])

function setButton(el: Element | ComponentPublicInstance | null, index: number): void {
  if (el instanceof HTMLButtonElement) buttons.value[index] = el
}

function select(id: string): void {
  emit('update:modelValue', id)
}

function onKeydown(event: KeyboardEvent, index: number): void {
  const last = buttons.value.length - 1
  if (last < 0) return
  let next = index
  switch (event.key) {
    case 'ArrowRight':
    case 'ArrowDown':
      next = index >= last ? 0 : index + 1
      break
    case 'ArrowLeft':
    case 'ArrowUp':
      next = index <= 0 ? last : index - 1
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
  select(tab.id)
  void nextTick(() => buttons.value[next]?.focus())
}
</script>

<template>
  <div class="tabs" role="tablist" :aria-label="label">
    <button
      v-for="(tab, index) in tabs"
      :id="idBase + '-tab-' + tab.id"
      :key="tab.id"
      :ref="(el) => setButton(el, index)"
      type="button"
      role="tab"
      class="tabs__tab"
      :aria-selected="modelValue === tab.id"
      :aria-controls="idBase + '-panel-' + tab.id"
      :tabindex="modelValue === tab.id ? 0 : -1"
      @click="select(tab.id)"
      @keydown="onKeydown($event, index)"
    >
      <span class="tabs__label">{{ tab.label }}</span>
      <span v-if="tab.count !== undefined" class="tabs__count gf-num">{{ tab.count }}</span>
    </button>
  </div>
</template>

<style scoped>
.tabs {
  display: flex;
  gap: var(--gf-space-xl);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  overflow-x: auto;
  overflow-y: hidden;
}

.tabs__tab {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-sm);
  min-height: var(--gf-control-height);
  margin-bottom: calc(-1 * var(--gf-border-width));
  padding: 0 2px var(--gf-space-sm);
  border: 0;
  border-bottom: 2px solid transparent;
  border-radius: 0;
  background-color: transparent;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-medium);
  white-space: nowrap;
  transition: color var(--gf-duration-fast) var(--gf-ease-out),
    border-color var(--gf-duration-fast) var(--gf-ease-out);
}

.tabs__tab:hover {
  color: var(--gf-color-ink);
}

.tabs__tab[aria-selected='true'] {
  color: var(--gf-color-ink);
  border-bottom-color: var(--gf-color-primary);
}

.tabs__tab:focus-visible {
  outline: var(--gf-focus-width) solid var(--gf-color-focus);
  outline-offset: 2px;
  border-radius: var(--gf-radius-xs);
}

.tabs__count {
  padding: 1px 6px;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  line-height: var(--gf-leading-badge);
  color: var(--gf-color-ink-secondary);
}

.tabs__tab[aria-selected='true'] .tabs__count {
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
}

@media (max-width: 767px) {
  .tabs {
    gap: var(--gf-space-lg);
  }

  .tabs__tab {
    min-height: var(--gf-control-height-touch);
  }
}
</style>
