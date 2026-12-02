<script setup lang="ts">
import type { Tone } from '@/types/labels'

withDefaults(
  defineProps<{
    tone: Tone
    label: string
    dot?: boolean
    size?: 'sm' | 'md'
  }>(),
  { dot: false, size: 'md' },
)
</script>

<template>
  <span class="gf-badge" :class="[`gf-badge--${tone}`, size === 'sm' && 'gf-badge--sm']">
    <span v-if="dot" class="gf-badge__dot" aria-hidden="true" />
    {{ label }}
  </span>
</template>

<style scoped>
.gf-badge {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  padding: 2px 6px;
  border: var(--gf-border-width) solid transparent;
  border-radius: var(--gf-radius-xs);
  font-size: var(--gf-text-badge);
  line-height: var(--gf-leading-badge);
  letter-spacing: var(--gf-tracking-badge);
  font-weight: var(--gf-weight-semibold);
  white-space: nowrap;
}

.gf-badge--sm {
  font-size: var(--gf-text-badge);
  padding: 1px 5px;
}

.gf-badge__dot {
  width: var(--gf-dot-size);
  height: var(--gf-dot-size);
  border-radius: var(--gf-radius-pill);
  background-color: currentColor;
}

.gf-badge--success {
  background-color: var(--gf-color-success-bg);
  border-color: var(--gf-color-success-border);
  color: var(--gf-color-success-ink);
}

.gf-badge--info {
  background-color: var(--gf-color-info-bg);
  border-color: var(--gf-color-info-border);
  color: var(--gf-color-info);
}

.gf-badge--warning {
  background-color: var(--gf-color-warning-bg);
  border-color: var(--gf-color-warning-border);
  color: var(--gf-color-warning-ink);
}

.gf-badge--danger {
  background-color: var(--gf-color-danger-bg);
  border-color: var(--gf-color-danger-border);
  color: var(--gf-color-danger);
}

.gf-badge--neutral {
  background-color: var(--gf-color-neutral-bg);
  border-color: var(--gf-color-neutral-border);
  color: var(--gf-color-neutral-ink);
}
</style>
