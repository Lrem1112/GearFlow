<script setup lang="ts">
import { computed, ref } from 'vue'

import AppIcon from '@/components/AppIcon.vue'
import { PLACEHOLDER_PHOTOS, assetSrc } from './evidence'
import { toApiError, uploadEvidence } from '@/api'
import type { Evidence, EvidencePurpose } from '@/types/entities'

/**
 * Evidence upload.
 *
 * The picker offers a small set of sample photos and every pick goes through
 * api.uploadEvidence() with an object reference — the same call shape a real
 * adapter uses with a stored object key. Failures keep the chosen reference so
 * 「重新上传」 retries the same photo instead of asking the operator to shoot
 * again (05 A.6 / A.11).
 */
const props = withDefaults(
  defineProps<{
    modelValue: Evidence[]
    purpose: EvidencePurpose
    label: string
    hint?: string
    max?: number
    disabled?: boolean
  }>(),
  { hint: '', max: 5, disabled: false },
)

const emit = defineEmits<{ (event: 'update:modelValue', value: Evidence[]): void }>()

const pickerOpen = ref(false)
const uploading = ref<string | null>(null)
const failedRef = ref<string | null>(null)
const error = ref('')

const atLimit = computed(() => props.modelValue.length >= props.max)

async function upload(reference: string): Promise<void> {
  if (props.disabled) return
  if (atLimit.value) {
    error.value = `单次最多 ${props.max} 张，请分批上传`
    return
  }
  error.value = ''
  uploading.value = reference
  try {
    const evidence = await uploadEvidence({ purpose: props.purpose, object_reference: reference })
    emit('update:modelValue', [...props.modelValue, evidence])
    failedRef.value = null
    pickerOpen.value = false
  } catch (caught) {
    const apiError = toApiError(caught)
    failedRef.value = reference
    error.value = `照片上传失败：${apiError.message}`
  } finally {
    uploading.value = null
  }
}

function retry(): void {
  const reference = failedRef.value
  if (reference) void upload(reference)
}

function remove(index: number): void {
  emit(
    'update:modelValue',
    props.modelValue.filter((_, position) => position !== index),
  )
  if (error.value.startsWith('单次最多')) error.value = ''
}
</script>

<template>
  <div class="ev" role="group" :aria-label="label">
    <ul v-if="modelValue.length" class="ev__list">
      <li v-for="(item, index) in modelValue" :key="item.evidence_id" class="ev__item">
        <img class="ev__thumb" :src="assetSrc(item.object_reference)" :alt="label + ' 第 ' + (index + 1) + ' 张'" />
        <div class="ev__item-foot">
          <span class="ev__id gf-mono">{{ item.evidence_id }}</span>
          <button
            type="button"
            class="gf-icon-btn"
            :aria-label="'移除第 ' + (index + 1) + ' 张照片'"
            :disabled="disabled"
            @click="remove(index)"
          >
            <AppIcon name="close" :size="14" />
          </button>
        </div>
      </li>
    </ul>
    <p v-if="!modelValue.length" class="gf-hint">{{ hint || '尚未上传照片' }}</p>

    <div class="ev__tools">
      <button
        type="button"
        class="gf-btn gf-btn--sm"
        :disabled="disabled || atLimit || uploading !== null"
        :aria-expanded="pickerOpen"
        @click="pickerOpen = !pickerOpen"
      >
        <AppIcon name="camera" :size="14" />
        {{ pickerOpen ? '收起照片选项' : '选择照片' }}
      </button>
      <span class="ev__count gf-num">{{ modelValue.length }} / {{ max }}</span>
    </div>

    <div v-if="pickerOpen" class="ev__picker">
      <p class="gf-hint">当前使用示例照片演示留证流程。</p>
      <ul class="ev__options">
        <li v-for="option in PLACEHOLDER_PHOTOS" :key="option.id">
          <button
            type="button"
            class="ev__option"
            :disabled="disabled || uploading !== null"
            @click="upload(option.reference)"
          >
            <img :src="assetSrc(option.reference)" alt="" class="ev__option-img" />
            <span class="ev__option-label">{{ option.label }}</span>
          </button>
        </li>
      </ul>
    </div>

    <p v-if="uploading" class="ev__status" role="status">正在上传照片…</p>
    <p v-if="error" class="ev__error" role="alert">
      <AppIcon name="alert" :size="14" />
      <span>{{ error }}</span>
      <button v-if="failedRef" type="button" class="gf-btn gf-btn--sm ev__retry" @click="retry">
        <AppIcon name="reset" :size="14" />
        重新上传
      </button>
    </p>
    <p class="gf-hint">单次最多 {{ max }} 张；上传失败会保留已填内容，可直接重试。</p>
  </div>
</template>

<style scoped>
.ev {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  min-width: 0;
}

.ev__list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(112px, 1fr));
  gap: var(--gf-space-sm);
}

.ev__item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  padding: var(--gf-space-xs);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
}

.ev__thumb {
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
}

.ev__item-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-xs);
}

.ev__id {
  font-family: var(--gf-font-mono);
  font-variant-numeric: tabular-nums;
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.ev__tools {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
}

.ev__count {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.ev__picker {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.ev__options {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));
  gap: var(--gf-space-sm);
}

.ev__option {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  width: 100%;
  padding: var(--gf-space-xs);
  border: var(--gf-border-width) solid var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
  text-align: left;
  transition: border-color var(--gf-duration-fast) var(--gf-ease-out);
}

.ev__option:hover:not(:disabled) {
  border-color: var(--gf-color-primary);
}

.ev__option:disabled {
  opacity: 0.6;
}

.ev__option-img {
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
}

.ev__option-label {
  line-height: 1.3;
}

.ev__status {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-info);
}

.ev__error {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
  color: var(--gf-color-danger);
  font-size: var(--gf-text-micro);
}

.ev__retry {
  flex: none;
}

@media (max-width: 767px) {
  .ev__list {
    grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));
  }

  .ev__option {
    min-height: var(--gf-control-height-touch);
  }
}
</style>
