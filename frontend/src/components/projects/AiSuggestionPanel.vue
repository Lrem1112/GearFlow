<script setup lang="ts">
import { onBeforeUnmount, reactive, ref, watch } from 'vue'

import AppIcon from '@/components/AppIcon.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import type { AiGatewaySettings } from '@/stores/aiSettings'
import type { Suggestion } from '@/types/entities'
import { CATEGORY_LABELS } from '@/types/labels'

type AiState = 'idle' | 'loading' | 'success' | 'empty' | 'error' | 'timeout' | 'quota'

const props = defineProps<{
  state: AiState
  suggestions: Suggestion[]
  adoptedIds: string[]
  ignoredIds: string[]
  canGenerate: boolean
  disabled: boolean
  notice: string
  settings: AiGatewaySettings
  /** Controlled open state of the "API 设置" fold; parent can auto-expand it. */
  configOpen?: boolean
  /** The drawer already owns the heading; hide the panel's own header there. */
  hideHead?: boolean
}>()

const emit = defineEmits<{
  (event: 'generate'): void
  (event: 'retry'): void
  (event: 'cancel'): void
  (event: 'manual'): void
  (event: 'adopt', suggestionId: string): void
  (event: 'modify', suggestionId: string): void
  (event: 'ignore', suggestionId: string): void
  (event: 'settings-save', settings: AiGatewaySettings): void
  (event: 'update:configOpen', value: boolean): void
}>()

const configOpen = ref(props.configOpen ?? false)
const draft = reactive<AiGatewaySettings>({
  apiKey: props.settings.apiKey,
  baseUrl: props.settings.baseUrl,
  model: props.settings.model,
})
const hasSavedKey = (): boolean => Boolean(props.settings.apiKey)

// Keep the draft in sync when saved settings change externally (e.g. after save).
watch(
  () => props.settings,
  (next) => {
    draft.apiKey = next.apiKey
    draft.baseUrl = next.baseUrl
    draft.model = next.model
  },
)
// Honour an external open request (e.g. the parent auto-expands on AI_KEY_REQUIRED).
watch(
  () => props.configOpen,
  (open) => {
    configOpen.value = Boolean(open)
  },
)

function setConfigOpen(open: boolean): void {
  configOpen.value = open
  emit('update:configOpen', open)
}

function toggleConfig(): void {
  setConfigOpen(!configOpen.value)
}

function resetDraft(): void {
  draft.apiKey = props.settings.apiKey
  draft.baseUrl = props.settings.baseUrl
  draft.model = props.settings.model
  setConfigOpen(false)
}

function saveSettings(): void {
  emit('settings-save', { ...draft })
  setConfigOpen(false)
}

const TITLES: Record<Exclude<AiState, 'idle'>, string> = {
  loading: '正在生成建议…',
  success: '建议已生成',
  empty: '没有找到合适的建议',
  error: '建议生成失败',
  timeout: '建议生成超时',
  quota: '今日建议额度已用完',
}

const showSkeleton = ref(false)
let skeletonTimer: ReturnType<typeof setTimeout> | null = null

watch(
  () => props.state,
  (state) => {
    if (skeletonTimer !== null) {
      clearTimeout(skeletonTimer)
      skeletonTimer = null
    }
    if (state === 'loading') {
      showSkeleton.value = false
      skeletonTimer = setTimeout(() => {
        showSkeleton.value = true
      }, 300)
    } else {
      showSkeleton.value = false
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  if (skeletonTimer !== null) clearTimeout(skeletonTimer)
})

const REASONS: Record<Exclude<AiState, 'idle'>, string> = {
  loading: '按拍摄描述匹配台账中的可用型号。',
  success: '逐项采纳或忽略；采纳后才会写入设备清单。',
  empty: '可能描述太笼统，可补充场景或细节后重试。',
  error: '服务暂不可用；可重新生成，或直接手动选择设备，不影响提交。',
  timeout: '这次生成没有完成；可重新生成或手动选择设备。',
  quota: '今日额度已用完，明日恢复；可先手动选择设备，不影响提交。',
}

function isAdopted(id: string): boolean {
  return props.adoptedIds.includes(id)
}

function isIgnored(id: string): boolean {
  return props.ignoredIds.includes(id)
}

function isAccessory(suggestion: Suggestion): boolean {
  return suggestion.category_code === 'BAT' || suggestion.category_code === 'DAT'
}

function isCompatibilityBlocked(suggestion: Suggestion): boolean {
  return suggestion.compatibility === 'unknown' || suggestion.compatibility === 'mismatch'
}

function isAdoptBlocked(suggestion: Suggestion): boolean {
  return !suggestion.matched || isAccessory(suggestion) || isCompatibilityBlocked(suggestion)
}

function adoptTitle(suggestion: Suggestion): string {
  if (props.disabled) return '只读：非负责人不能采纳建议'
  if (!suggestion.matched) return '未匹配到台账型号，请在清单中手动选择'
  if (isAccessory(suggestion)) return '配件仅作防漏提示，请在清单中手动勾选'
  if (suggestion.compatibility === 'mismatch') return '规格不兼容，禁止一键采纳，请手动核对替换'
  if (suggestion.compatibility === 'unknown') return '兼容性未核实，禁止一键采纳，请到右侧手动确认'
  return `采纳建议：加入 ${suggestion.quantity} 个 ${suggestion.type_name} 实例`
}
</script>

<template>
  <section
    class="ai"
    :aria-labelledby="hideHead ? undefined : 'ai-title'"
    :aria-label="hideHead ? 'AI 建议' : undefined"
  >
    <header v-if="!hideHead" class="ai__head">
      <div class="ai__heading">
        <h2 id="ai-title" class="gf-section-title">AI 清单建议</h2>
        <p class="ai__sub">只生成可编辑草稿，采纳前不进入清单。</p>
      </div>
    </header>

    <div class="ai__config">
      <button
        type="button"
        class="ai__config-toggle gf-btn gf-btn--sm"
        :disabled="disabled"
        @click="toggleConfig"
      >
        <AppIcon name="shield" :size="14" />
        API 设置{{ hasSavedKey() ? '（已配置）' : '' }}
        <AppIcon name="chevron-down" :size="14" :class="{ 'is-open': configOpen }" />
      </button>
      <div v-if="configOpen" class="ai__config-body">
        <div class="gf-field">
          <label class="gf-label" for="ai-api-key">API Key</label>
          <input
            id="ai-api-key"
            v-model="draft.apiKey"
            type="password"
            autocomplete="off"
            class="gf-input"
            placeholder="sk-…"
          />
        </div>
        <div class="gf-field">
          <label class="gf-label" for="ai-api-base">接口地址（Base URL）</label>
          <input
            id="ai-api-base"
            v-model="draft.baseUrl"
            type="text"
            autocomplete="off"
            class="gf-input"
            placeholder="https://api.deepseek.com"
          />
        </div>
        <div class="gf-field">
          <label class="gf-label" for="ai-api-model">模型名称</label>
          <input
            id="ai-api-model"
            v-model="draft.model"
            type="text"
            autocomplete="off"
            class="gf-input"
            placeholder="deepseek-chat"
          />
        </div>
        <p class="ai__config-hint">
          Key 会随本次建议请求发送到服务器代理转发，服务端不持久化、不记日志；请优先使用 HTTPS 访问。
        </p>
        <div class="ai__config-actions">
          <button type="button" class="gf-btn gf-btn--sm" :disabled="disabled" @click="saveSettings">保存</button>
          <button
            type="button"
            class="gf-btn gf-btn--sm gf-btn--quiet"
            :disabled="disabled"
            @click="resetDraft"
          >
            取消
          </button>
        </div>
      </div>
    </div>

    <div class="ai__body" aria-live="polite">
      <div v-if="state === 'idle'" class="ai__idle">
        <span class="ai__icon" aria-hidden="true">
          <AppIcon name="camera" :size="18" />
        </span>
        <p class="ai__idle-text">
          填写拍摄描述后生成建议草稿；采纳前不进入清单，也不影响审批。
        </p>
        <button
          type="button"
          class="gf-btn gf-btn--primary gf-btn--sm"
          :disabled="disabled || !canGenerate"
          :title="
            disabled
              ? '只读：非负责人不能生成建议'
              : canGenerate
                ? '按拍摄描述生成清单建议'
                : '先填写拍摄描述'
          "
          @click="emit('generate')"
        >
          <AppIcon name="plus" :size="14" />
          生成清单建议
        </button>
        <p v-if="!canGenerate && !disabled" class="ai__hint">
          先填写拍摄描述，再生成建议。
        </p>
        <p v-if="notice" class="ai__notice">{{ notice }}</p>
      </div>

      <div v-else-if="state === 'loading'" class="ai__loading">
        <div v-if="showSkeleton" class="ai__skeleton" aria-hidden="true">
          <span v-for="row in 3" :key="row" class="ai__skeleton-row" />
        </div>
        <p class="ai__status">{{ TITLES.loading }}</p>
        <p class="ai__hint">{{ REASONS.loading }}</p>
        <p v-if="notice" class="ai__notice">{{ notice }}</p>
      </div>

      <div v-else-if="state === 'success'" class="ai__success">
        <p class="ai__status">{{ TITLES.success }}</p>
        <p class="ai__hint">{{ REASONS.success }}</p>
        <p v-if="notice" class="ai__notice">{{ notice }}</p>
        <ul class="ai__list">
          <li
            v-for="suggestion in suggestions"
            :key="suggestion.suggestion_id"
            class="ai__item"
            :class="{ 'is-muted': isIgnored(suggestion.suggestion_id) }"
          >
            <div class="ai__item-head">
              <span class="ai__item-name">{{ suggestion.type_name }}</span>
              <span class="ai__item-category">{{ CATEGORY_LABELS[suggestion.category_code] }}</span>
              <span class="ai__item-qty gf-num">×{{ suggestion.quantity }}</span>
              <StatusBadge
                v-if="isAdopted(suggestion.suggestion_id)"
                tone="success"
                label="已采纳"
                size="sm"
              />
              <StatusBadge
                v-else-if="isIgnored(suggestion.suggestion_id)"
                tone="neutral"
                label="已忽略"
                size="sm"
              />
              <StatusBadge
                v-else-if="!suggestion.matched"
                tone="warning"
                label="待人工处理"
                size="sm"
              />
              <StatusBadge
                v-else-if="suggestion.compatibility === 'mismatch'"
                tone="danger"
                label="规格不兼容"
                size="sm"
              />
              <StatusBadge
                v-else-if="suggestion.compatibility === 'unknown'"
                tone="warning"
                label="待人工核实"
                size="sm"
              />
              <StatusBadge
                v-else-if="isAccessory(suggestion)"
                tone="neutral"
                label="仅提示"
                size="sm"
              />
            </div>
            <p class="ai__reason">{{ suggestion.reason }}</p>
            <p v-if="!suggestion.matched" class="ai__hint">
              未匹配到台账型号；请手动在清单中选择，系统不会自动替换。
            </p>
            <p v-else-if="suggestion.compatibility === 'mismatch'" class="ai__hint">
              规格与所选机位不兼容，禁止一键采纳；请在右侧清单手动核对替换。
            </p>
            <p v-else-if="suggestion.compatibility === 'unknown'" class="ai__hint">
              规格兼容性未核实（待人工核实），禁止一键采纳；请在右侧手动确认后勾选。
            </p>
            <p v-else-if="isAccessory(suggestion)" class="ai__hint">
              配件仅作防漏提示，不会自动生成明细行；请手动勾选。
            </p>
            <div
              v-if="!isAdopted(suggestion.suggestion_id) && !isIgnored(suggestion.suggestion_id)"
              class="ai__item-actions"
            >
              <button
                type="button"
                class="gf-btn gf-btn--sm"
                :disabled="disabled || isAdoptBlocked(suggestion)"
                :title="adoptTitle(suggestion)"
                @click="emit('adopt', suggestion.suggestion_id)"
              >
                采纳
              </button>
              <button
                type="button"
                class="gf-btn gf-btn--sm"
                :disabled="disabled"
                :title="disabled ? '只读：非负责人不能操作 AI 面板' : '修改这条建议：到右侧清单手动选择实例'"
                @click="emit('modify', suggestion.suggestion_id)"
              >
                修改
              </button>
              <button
                type="button"
                class="gf-btn gf-btn--sm gf-btn--quiet"
                :disabled="disabled"
                :title="disabled ? '只读：非负责人不能操作 AI 面板' : '忽略这条建议'"
                @click="emit('ignore', suggestion.suggestion_id)"
              >
                忽略
              </button>
            </div>
          </li>
        </ul>
      </div>

      <div v-else class="ai__state">
        <span class="ai__icon" :class="`is-${state}`" aria-hidden="true">
          <AppIcon
            :name="state === 'quota' ? 'lock' : state === 'timeout' ? 'clock' : 'alert'"
            :size="18"
          />
        </span>
        <h3 class="ai__state-title">{{ TITLES[state] }}</h3>
        <p class="ai__state-reason">{{ REASONS[state] }}</p>
        <p v-if="notice" class="ai__notice">{{ notice }}</p>
      </div>
    </div>

    <footer v-if="state !== 'idle'" class="ai__foot">
      <p class="ai__foot-hint">AI 只生成草稿；采纳后仍需人工确认清单。</p>
      <div class="ai__foot-actions">
        <button
          v-if="state === 'loading'"
          type="button"
          class="gf-btn gf-btn--sm"
          :disabled="disabled"
          @click="emit('cancel')"
        >
          取消
        </button>
        <button
          v-else
          type="button"
          class="gf-btn gf-btn--sm"
          :disabled="state === 'quota' || disabled"
          :title="
            disabled
              ? '只读：非负责人不能操作 AI 面板'
              : state === 'quota'
                ? '今日额度已用完，明日恢复；可先手动选择'
                : '按当前描述重新生成清单建议'
          "
          @click="emit('retry')"
        >
          <AppIcon name="reset" :size="14" />
          重新生成
        </button>
        <button
          type="button"
          class="gf-btn gf-btn--sm"
          :disabled="disabled"
          title="转手动选择：在右侧清单勾选实例"
          @click="emit('manual')"
        >
          手动选择
          <AppIcon name="arrow-right" :size="14" />
        </button>
      </div>
    </footer>
  </section>
</template>

<style scoped>
.ai {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.ai__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
}

.ai__heading {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.ai__sub {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.ai__config {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.ai__config-toggle {
  align-self: flex-start;
}

.ai__config-toggle .is-open {
  transform: rotate(180deg);
}

.ai__config-body {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.ai__config-hint {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
  overflow-wrap: anywhere;
}

.ai__config-actions {
  display: flex;
  gap: var(--gf-space-xs);
}

.ai__body {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.ai__idle {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--gf-space-sm);
}

.ai__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--gf-control-height);
  height: var(--gf-control-height);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
}

.ai__icon.is-error,
.ai__icon.is-timeout {
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.ai__icon.is-quota {
  background-color: var(--gf-color-neutral-bg);
  color: var(--gf-color-neutral-ink);
}

.ai__idle-text {
  max-width: 52ch;
  color: var(--gf-color-ink-secondary);
}

.ai__loading {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.ai__skeleton {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.ai__skeleton-row {
  height: var(--gf-control-height);
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
  animation: ai-pulse 1.6s var(--gf-ease-in-out) infinite;
}

@keyframes ai-pulse {
  0%,
  100% {
    opacity: 0.55;
  }
  50% {
    opacity: 1;
  }
}

.ai__status {
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink);
}

.ai__hint {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.ai__list {
  display: flex;
  flex-direction: column;
}

.ai__item {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  padding: var(--gf-space-md) 0;
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.ai__item:first-child {
  border-top: 0;
}

.ai__item.is-muted {
  opacity: 0.62;
}

.ai__item-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-xs) var(--gf-space-sm);
}

.ai__item-name {
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink);
}

.ai__item-category {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.ai__item-qty {
  font-family: var(--gf-font-mono);
  font-size: var(--gf-text-code);
  color: var(--gf-color-ink-secondary);
}

.ai__reason {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  overflow-wrap: anywhere;
}

.ai__item-actions {
  display: flex;
  gap: var(--gf-space-xs);
  margin-top: var(--gf-space-xs);
}

.ai__state {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--gf-space-sm);
}

.ai__state-title {
  font-size: var(--gf-text-title);
  line-height: var(--gf-leading-title);
  letter-spacing: var(--gf-tracking-title);
}

.ai__state-reason {
  max-width: 56ch;
  color: var(--gf-color-ink-secondary);
}

.ai__notice {
  width: 100%;
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  overflow-wrap: anywhere;
}

.ai__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
  padding-top: var(--gf-space-md);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.ai__foot-hint {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.ai__foot-actions {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
}

@media (max-width: 480px) {
  .ai {
    padding: var(--gf-space-md);
  }
}
</style>
