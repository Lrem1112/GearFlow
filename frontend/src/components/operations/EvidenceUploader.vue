<script setup lang="ts">
import { computed, ref } from 'vue'

import AppIcon from '@/components/AppIcon.vue'
import { isDemoToolsEnabled, isModuleReal, toApiError, uploadEvidence } from '@/api'
import type { Evidence, EvidencePurpose } from '@/types/entities'
import { MAX_EVIDENCE_BYTES, PLACEHOLDER_PHOTOS, assetSrc } from './evidence'

type FailedPayload = { kind: 'file'; file: File } | { kind: 'ref'; reference: string }

/**
 * Evidence upload.
 *
 * Supports native mobile camera capture (`capture="environment"`), local image
 * picking with a 5 MB client pre-check, and bundled demo sample photos when
 * demo tools or mock mode are active. Failed uploads keep the exact File or
 * reference so 「重新上传」 retries without asking the operator to reshoot.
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

const cameraInputRef = ref<HTMLInputElement | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const pickerOpen = ref(false)
const uploading = ref<string | null>(null)
const failedPayload = ref<FailedPayload | null>(null)
const error = ref('')

const atLimit = computed(() => props.modelValue.length >= props.max)
const showSamplePicker = computed(() => !isModuleReal('files') || isDemoToolsEnabled())

function triggerCamera(): void {
  if (props.disabled || atLimit.value || uploading.value !== null) return
  cameraInputRef.value?.click()
}

function triggerFile(): void {
  if (props.disabled || atLimit.value || uploading.value !== null) return
  fileInputRef.value?.click()
}

async function uploadFile(file: File): Promise<void> {
  if (props.disabled) return
  if (atLimit.value) {
    error.value = `单次最多 ${props.max} 张，请分批上传`
    return
  }
  error.value = ''
  uploading.value = file.name
  try {
    const evidence = await uploadEvidence({ purpose: props.purpose, file })
    emit('update:modelValue', [...props.modelValue, evidence])
    failedPayload.value = null
    pickerOpen.value = false
  } catch (caught) {
    const apiError = toApiError(caught)
    failedPayload.value = { kind: 'file', file }
    error.value = `照片上传失败：${apiError.message}`
  } finally {
    uploading.value = null
  }
}

async function uploadSample(reference: string): Promise<void> {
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
    failedPayload.value = null
    pickerOpen.value = false
  } catch (caught) {
    const apiError = toApiError(caught)
    failedPayload.value = { kind: 'ref', reference }
    error.value = `照片上传失败：${apiError.message}`
  } finally {
    uploading.value = null
  }
}

function onFileSelected(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || props.disabled) return
  if (atLimit.value) {
    error.value = `单次最多 ${props.max} 张，请分批上传`
    return
  }
  if (file.type && !file.type.startsWith('image/')) {
    failedPayload.value = null
    error.value = '仅支持上传图片格式文件（JPG / PNG / WebP 等）'
    return
  }
  if (file.size > MAX_EVIDENCE_BYTES) {
    failedPayload.value = null
    error.value = '单张图片不能超过 5 MB，请压缩或重新拍摄'
    return
  }
  void uploadFile(file)
}

function retry(): void {
  const payload = failedPayload.value
  if (!payload) return
  if (payload.kind === 'file') void uploadFile(payload.file)
  else void uploadSample(payload.reference)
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
    <input
      ref="cameraInputRef"
      type="file"
      accept="image/*"
      capture="environment"
      aria-hidden="true"
      tabindex="-1"
      class="gf-visually-hidden"
      data-testid="evidence-camera-input"
      @change="onFileSelected"
    />
    <input
      ref="fileInputRef"
      type="file"
      accept="image/*"
      aria-hidden="true"
      tabindex="-1"
      class="gf-visually-hidden"
      data-testid="evidence-file-input"
      @change="onFileSelected"
    />

    <ul v-if="modelValue.length" class="ev__list">
      <li v-for="(item, index) in modelValue" :key="item.evidence_id" class="ev__item">
        <img
          class="ev__thumb"
          :src="assetSrc(item.object_reference, item.evidence_id)"
          :alt="label + ' 第 ' + (index + 1) + ' 张'"
        />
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
        class="gf-btn gf-btn--sm ev__action-btn"
        data-testid="evidence-camera-btn"
        :disabled="disabled || atLimit || uploading !== null"
        @click="triggerCamera"
      >
        <AppIcon name="camera" :size="14" />
        拍照留证
      </button>
      <button
        type="button"
        class="gf-btn gf-btn--sm ev__action-btn"
        data-testid="evidence-file-btn"
        :disabled="disabled || atLimit || uploading !== null"
        @click="triggerFile"
      >
        <AppIcon name="plus" :size="14" />
        选择图片
      </button>
      <button
        v-if="showSamplePicker"
        type="button"
        class="gf-btn gf-btn--sm gf-btn--quiet ev__action-btn"
        data-testid="evidence-sample-btn"
        :disabled="disabled || atLimit || uploading !== null"
        :aria-expanded="pickerOpen"
        @click="pickerOpen = !pickerOpen"
      >
        {{ pickerOpen ? '收起示例图' : '示例照片' }}
      </button>
      <span class="ev__count gf-num">{{ modelValue.length }} / {{ max }}</span>
    </div>

    <div v-if="pickerOpen && showSamplePicker" class="ev__picker">
      <p class="gf-hint">演示示例照片（也可直接用上方「拍照留证 / 选择图片」上传真实图片）。</p>
      <ul class="ev__options">
        <li v-for="option in PLACEHOLDER_PHOTOS" :key="option.id">
          <button
            type="button"
            class="ev__option"
            :disabled="disabled || uploading !== null"
            @click="uploadSample(option.reference)"
          >
            <img :src="assetSrc(option.reference)" alt="" class="ev__option-img" />
            <span class="ev__option-label">{{ option.label }}</span>
          </button>
        </li>
      </ul>
    </div>

    <p v-if="uploading" class="ev__status" role="status">正在上传照片…</p>
    <p v-if="error" class="ev__error" role="alert" data-testid="evidence-error">
      <AppIcon name="alert" :size="14" />
      <span>{{ error }}</span>
      <button
        v-if="failedPayload"
        type="button"
        class="gf-btn gf-btn--sm ev__retry"
        data-testid="evidence-retry-btn"
        @click="retry"
      >
        <AppIcon name="reset" :size="14" />
        重新上传
      </button>
    </p>
    <p class="gf-hint">单次最多 {{ max }} 张、单张不超过 5 MB；上传失败会保留已填内容，可直接重试。</p>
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
  flex-wrap: wrap;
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

  .ev__action-btn,
  .ev__option {
    min-height: var(--gf-control-height-touch);
  }
}
</style>
