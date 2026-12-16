<script setup lang="ts">
/**
 * 留证图片预览弹窗：点击页面里的留证编号 / 缩略图后在当前页弹出小窗口查看，
 * 不再新开浏览器标签页。多张留证时可左右切换。
 */
import { computed, ref, useId, watch } from 'vue'

import AppIcon from '@/components/AppIcon.vue'
import type { PreviewImage } from '@/components/operations/evidence'
import { useModalDialog } from '@/composables/useModalDialog'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    images: PreviewImage[]
    initialIndex?: number
  }>(),
  { initialIndex: 0 },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
}>()

const titleId = useId()
const dialogRef = ref<HTMLDialogElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)

const index = ref(0)
const failed = ref(false)
const total = computed(() => props.images.length)
const safeIndex = computed(() =>
  total.value === 0 ? 0 : Math.min(Math.max(index.value, 0), total.value - 1),
)
const active = computed(() => props.images[safeIndex.value] ?? null)

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      index.value = props.initialIndex
      failed.value = false
    }
  },
  { immediate: true },
)
watch(
  () => props.initialIndex,
  (value) => {
    if (props.modelValue) index.value = value
  },
)
watch(active, () => {
  failed.value = false
})

function prev(): void {
  if (total.value <= 1) return
  index.value = (safeIndex.value - 1 + total.value) % total.value
}

function next(): void {
  if (total.value <= 1) return
  index.value = (safeIndex.value + 1) % total.value
}

const { requestClose, onPointerDown, onPointerUp, onCancel, onNativeClose } = useModalDialog({
  dialogRef,
  panelRef,
  isOpen: () => props.modelValue,
  onRequestClose: () => emit('update:modelValue', false),
})
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialogRef"
      class="ev-preview"
      :aria-labelledby="titleId"
      @pointerdown="onPointerDown"
      @pointerup="onPointerUp"
      @cancel="onCancel"
      @close="onNativeClose"
      @keydown.left.prevent="prev"
      @keydown.right.prevent="next"
    >
      <section ref="panelRef" class="ev-preview__panel" data-testid="evidence-preview">
        <header class="ev-preview__head">
          <div class="ev-preview__heading">
            <h2 :id="titleId" class="ev-preview__title">留证图片</h2>
            <p v-if="active" class="ev-preview__caption gf-mono">
              {{ active.caption ?? active.id }}
            </p>
          </div>
          <button type="button" class="gf-icon-btn" aria-label="关闭预览" @click="requestClose">
            <AppIcon name="close" :size="16" />
          </button>
        </header>

        <div class="ev-preview__stage">
          <button
            v-if="total > 1"
            type="button"
            class="gf-btn gf-btn--sm ev-preview__nav"
            aria-label="上一张"
            @click="prev"
          >
            <span class="ev-preview__flip"><AppIcon name="chevron-right" :size="14" /></span>
          </button>

          <figure v-if="active" class="ev-preview__figure">
            <img
              v-if="!failed"
              class="ev-preview__img"
              :src="active.src"
              :alt="active.caption ?? '留证图片'"
              @error="failed = true"
            />
            <p v-else class="ev-preview__error">图片加载失败，请关闭后重试或刷新页面。</p>
          </figure>
          <p v-else class="ev-preview__error">没有可预览的留证图片。</p>

          <button
            v-if="total > 1"
            type="button"
            class="gf-btn gf-btn--sm ev-preview__nav"
            aria-label="下一张"
            @click="next"
          >
            <AppIcon name="chevron-right" :size="14" />
          </button>
        </div>

        <footer v-if="total > 1" class="ev-preview__foot">
          <span class="gf-mono">{{ safeIndex + 1 }} / {{ total }}</span>
        </footer>
      </section>
    </dialog>
  </Teleport>
</template>

<style scoped>
.ev-preview {
  position: fixed;
  inset: 0;
  margin: auto;
  width: min(880px, calc(100vw - 2 * var(--gf-space-xl)));
  max-width: none;
  max-height: calc(100dvh - 2 * var(--gf-space-xl));
  padding: 0;
  border: 0;
  border-radius: var(--gf-radius-md);
  background-color: transparent;
  color: var(--gf-color-ink);
  overscroll-behavior: contain;
}

.ev-preview::backdrop {
  background-color: var(--gf-color-scrim);
}

.ev-preview__panel {
  display: flex;
  flex-direction: column;
  max-height: calc(100dvh - 2 * var(--gf-space-xl));
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-modal);
  overflow: hidden;
}

.ev-preview__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-md);
  padding: var(--gf-space-md) var(--gf-space-lg);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.ev-preview__heading {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.ev-preview__title {
  font-size: var(--gf-text-title);
  line-height: var(--gf-leading-title);
  letter-spacing: var(--gf-tracking-title);
}

.ev-preview__caption {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  overflow-wrap: anywhere;
}

.ev-preview__stage {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md) var(--gf-space-lg);
  background-color: var(--gf-color-surface-soft);
  overflow: auto;
  overscroll-behavior: contain;
}

.ev-preview__figure {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 1 1 auto;
  min-width: 0;
  margin: 0;
}

.ev-preview__img {
  display: block;
  max-width: 100%;
  max-height: min(70dvh, 640px);
  object-fit: contain;
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
}

.ev-preview__error {
  padding: var(--gf-space-2xl) var(--gf-space-lg);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  text-align: center;
}

.ev-preview__nav {
  flex: none;
}

.ev-preview__flip {
  display: inline-flex;
  transform: rotate(180deg);
}

.ev-preview__foot {
  display: flex;
  justify-content: center;
  padding: var(--gf-space-sm);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}
</style>
