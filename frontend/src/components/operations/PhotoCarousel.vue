<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import AppIcon from '@/components/AppIcon.vue'

/**
 * Baseline close-up pager (05 A.6: 「◀ 1/3 ▶」). Wraps around, announces the
 * position politely, and answers ArrowLeft / ArrowRight while focused.
 */
const props = defineProps<{
  images: Array<{ id: string; src: string; caption: string }>
  label: string
  emptyText: string
}>()

const index = ref(0)
const total = computed(() => props.images.length)
const current = computed(() => props.images[index.value] ?? null)

watch(
  () => props.images,
  () => {
    index.value = 0
  },
)

function prev(): void {
  if (!total.value) return
  index.value = (index.value - 1 + total.value) % total.value
}

function next(): void {
  if (!total.value) return
  index.value = (index.value + 1) % total.value
}
</script>

<template>
  <figure class="car">
    <div
      class="car__frame"
      role="group"
      :aria-label="label"
      tabindex="0"
      @keydown.left.prevent="prev"
      @keydown.right.prevent="next"
    >
      <img v-if="current" class="car__img" :src="current.src" :alt="current.caption" />
      <p v-else class="car__empty">{{ emptyText }}</p>
    </div>
    <figcaption class="car__foot">
      <div class="car__nav">
        <button type="button" class="gf-btn gf-btn--sm car__arrow" aria-label="上一张" @click="prev">
          <span class="car__flip"><AppIcon name="chevron-right" :size="14" /></span>
        </button>
        <span class="car__counter gf-mono" aria-live="polite">{{ total ? index + 1 : 0 }} / {{ total }}</span>
        <button type="button" class="gf-btn gf-btn--sm car__arrow" aria-label="下一张" @click="next">
          <AppIcon name="chevron-right" :size="14" />
        </button>
      </div>
      <p class="car__caption">{{ current ? current.caption : emptyText }}</p>
    </figcaption>
  </figure>
</template>

<style scoped>
.car {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  min-width: 0;
  margin: 0;
}

.car__frame {
  display: flex;
  align-items: center;
  justify-content: center;
  aspect-ratio: 4 / 3;
  max-height: 240px;
  overflow: hidden;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface-soft);
}

.car__frame:focus-visible {
  outline: var(--gf-focus-width) solid var(--gf-color-focus);
  outline-offset: 2px;
}

.car__img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.car__empty {
  padding: var(--gf-space-lg);
  text-align: center;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.car__foot {
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
}

.car__nav {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
}

.car__arrow {
  width: var(--gf-control-height-sm);
  min-width: var(--gf-control-height-sm);
  padding: 0;
}

.car__flip {
  display: inline-flex;
  transform: rotate(180deg);
}

.car__counter {
  min-width: 5ch;
  text-align: center;
  font-family: var(--gf-font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--gf-text-code);
  color: var(--gf-color-ink-secondary);
}

.car__caption {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  min-width: 0;
  overflow-wrap: anywhere;
}

@media (max-width: 767px) {
  .car__arrow {
    width: var(--gf-control-height-touch);
    min-width: var(--gf-control-height-touch);
    height: var(--gf-control-height-touch);
  }
}
</style>
