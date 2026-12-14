<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import type { AccessoryItem } from '../types/entities'

const props = withDefaults(
  defineProps<{
    items: AccessoryItem[]
    label?: string
    caption?: string
    foot?: string
  }>(),
  { label: '配件', caption: '', foot: '' },
)

const open = ref(false)
const trigger = ref<HTMLButtonElement | null>(null)
const anchor = ref({ top: 0, left: 0 })
const panelId = `acc-tip-${Math.random().toString(36).slice(2, 9)}`
const count = computed(() => props.items.length)

/** The table wrapper scrolls, so the panel is fixed-positioned and clamped to the viewport. */
function place(): void {
  const el = trigger.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  const width = 240
  const estimated = 58 + count.value * 26 + (props.foot ? 30 : 0)
  const left = Math.min(Math.max(12, rect.left), window.innerWidth - width - 12)
  const below = rect.bottom + 8
  const top =
    below + estimated > window.innerHeight - 12
      ? Math.max(12, rect.top - estimated - 8)
      : below
  anchor.value = { top, left }
}

function onDocumentPointerDown(event: PointerEvent): void {
  const target = event.target as HTMLElement | null
  if (!target) return
  if (target.closest('.acc-tip__panel') || target.closest('.acc-tip__trigger')) return
  close()
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape') return
  close()
  trigger.value?.focus()
}

function close(): void {
  open.value = false
  document.removeEventListener('pointerdown', onDocumentPointerDown, true)
  document.removeEventListener('keydown', onKeydown)
  window.removeEventListener('scroll', place, true)
  window.removeEventListener('resize', place)
}

async function toggle(): Promise<void> {
  if (open.value) {
    close()
    return
  }
  open.value = true
  place()
  document.addEventListener('pointerdown', onDocumentPointerDown, true)
  document.addEventListener('keydown', onKeydown)
  window.addEventListener('scroll', place, true)
  window.addEventListener('resize', place)
  await nextTick()
  place()
}

onBeforeUnmount(close)
</script>

<template>
  <span class="acc-tip">
    <button
      ref="trigger"
      type="button"
      class="acc-tip__trigger"
      :aria-expanded="open"
      :aria-controls="open ? panelId : undefined"
      @click.stop="toggle"
    >
      <AppIcon name="box" :size="13" />
      <span>{{ label }} {{ count }}</span>
    </button>
    <Teleport to="body">
      <div
        v-if="open"
        :id="panelId"
        class="acc-tip__panel"
        role="group"
        :aria-label="`${label} ${count} 项`"
        :style="{ top: anchor.top + 'px', left: anchor.left + 'px' }"
      >
        <p v-if="caption" class="acc-tip__caption">{{ caption }}</p>
        <ul class="acc-tip__list">
          <li v-for="item in items" :key="item.accessory_id">
            <span class="acc-tip__name">{{ item.name }}</span>
            <span class="acc-tip__qty gf-num">{{ item.expected_qty }} {{ item.unit }}</span>
          </li>
        </ul>
        <p v-if="foot" class="acc-tip__foot">{{ foot }}</p>
      </div>
    </Teleport>
  </span>
</template>

<style scoped>
.acc-tip {
  display: inline-flex;
  vertical-align: middle;
}

.acc-tip__trigger {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  min-height: 22px;
  padding: 0 var(--gf-space-sm);
  border: 1px solid var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-pill);
  background: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
  font-family: inherit;
  font-size: var(--gf-text-badge);
  line-height: var(--gf-leading-badge);
  cursor: pointer;
}

.acc-tip__trigger:hover {
  border-color: var(--gf-color-primary);
  color: var(--gf-color-primary-ink);
}

.acc-tip__trigger[aria-expanded='true'] {
  border-color: var(--gf-color-primary);
  background: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
}

@media (max-width: 768px) {
  .acc-tip__trigger {
    min-height: var(--gf-control-height-touch);
    padding: 0 var(--gf-space-md);
  }
}

.acc-tip__panel {
  position: fixed;
  z-index: 50;
  width: 240px;
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: 1px solid var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-md);
  background: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-modal);
}

.acc-tip__caption {
  margin: 0 0 var(--gf-space-xs);
  color: var(--gf-color-ink-muted);
  font-size: var(--gf-text-badge);
  line-height: var(--gf-leading-badge);
}

.acc-tip__list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.acc-tip__list li {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  padding: 3px 0;
  font-size: var(--gf-text-micro);
  line-height: 1.4;
}

.acc-tip__name {
  color: var(--gf-color-ink);
}

.acc-tip__qty {
  flex: none;
  color: var(--gf-color-ink-secondary);
}

.acc-tip__foot {
  margin: var(--gf-space-xs) 0 0;
  padding-top: var(--gf-space-xs);
  border-top: 1px solid var(--gf-color-hairline);
  color: var(--gf-color-ink-muted);
  font-size: var(--gf-text-badge);
  line-height: 1.5;
}
</style>
