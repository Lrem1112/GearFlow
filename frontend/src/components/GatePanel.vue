<script setup lang="ts">
import { useId } from 'vue'

import AppIcon from './AppIcon.vue'
import type { GateItem } from '@/types/entities'

withDefaults(
  defineProps<{
    title: string
    items: GateItem[]
    hint?: string
    openLabel?: string
    lockedLabel?: string
  }>(),
  { hint: '', openLabel: '门禁已通过', lockedLabel: '门禁未通过' },
)

const titleId = useId()
</script>

<template>
  <section class="gate" :aria-labelledby="titleId">
    <header class="gate__head">
      <h2 :id="titleId" class="gate__title">{{ title }}</h2>
      <span class="gate__state" :class="items.every((item) => item.ok) ? 'is-open' : 'is-locked'">
        {{ items.every((item) => item.ok) ? openLabel : lockedLabel }}
      </span>
    </header>
    <ul class="gate__list">
      <li v-for="item in items" :key="item.key" class="gate__item" :class="{ 'is-ok': item.ok }">
        <span class="gate__icon" aria-hidden="true">
          <AppIcon :name="item.ok ? 'check' : 'alert'" :size="14" />
        </span>
        <span class="gate__body">
          <span class="gate__label">{{ item.label }}</span>
          <span class="gate__detail">{{ item.detail }}</span>
        </span>
      </li>
    </ul>
    <p v-if="hint" class="gate__hint">{{ hint }}</p>
    <slot />
  </section>
</template>

<style scoped>
.gate {
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  padding: var(--gf-space-lg);
}

.gate__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  margin-bottom: var(--gf-space-md);
}

.gate__title {
  font-size: var(--gf-text-title);
  line-height: var(--gf-leading-title);
  letter-spacing: var(--gf-tracking-title);
}

.gate__state {
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  padding: 2px 6px;
  border-radius: var(--gf-radius-xs);
}

.gate__state.is-open {
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success-ink);
}

.gate__state.is-locked {
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.gate__list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.gate__item {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
}

.gate__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--gf-icon-size-lg);
  height: var(--gf-icon-size-lg);
  margin-top: 1px;
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.gate__item.is-ok .gate__icon {
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success);
}

.gate__body {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.gate__label {
  font-weight: var(--gf-weight-medium);
  color: var(--gf-color-ink);
}

.gate__detail {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  line-height: 1.4;
}

.gate__hint {
  margin-top: var(--gf-space-md);
  padding-top: var(--gf-space-md);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}
</style>
