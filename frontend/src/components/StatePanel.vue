<script setup lang="ts">
import AppIcon from './AppIcon.vue'
import type { IconName } from './icons'
import type { StateVariant } from '@/types/ui'

interface VariantCopy {
  icon: IconName
  title: string
  reason: string
  next: string
  retry: string
}

const COPY: Record<Exclude<StateVariant, 'loading'>, VariantCopy> = {
  empty: {
    icon: 'box',
    title: '这里还没有内容',
    reason: '当前条件下没有可显示的记录。',
    next: '调整筛选条件，或先创建第一条记录。',
    retry: '重新加载',
  },
  error: {
    icon: 'alert',
    title: '数据加载失败',
    reason: '数据没有成功加载。',
    next: '重试一次；若仍失败，请稍后再试。',
    retry: '重试',
  },
  forbidden: {
    icon: 'lock',
    title: '当前身份无权访问',
    reason: '这个页面需要更高的角色或项目身份。',
    next: '请使用具备该权限的账号登录，或联系系统管理员开通。',
    retry: '重试',
  },
}

const props = withDefaults(
  defineProps<{
    variant: StateVariant
    title?: string
    reason?: string
    next?: string
    retryLabel?: string
    /** Action icon; navigation uses the generic arrow, retries keep the reset glyph. */
    actionIcon?: IconName
    rows?: number
    compact?: boolean
    showRetry?: boolean
  }>(),
  {
    title: '',
    reason: '',
    next: '',
    retryLabel: '',
    actionIcon: 'reset',
    rows: 5,
    compact: false,
    showRetry: true,
  },
)

const emit = defineEmits<{ (event: 'retry'): void }>()

function copy(): VariantCopy {
  if (props.variant === 'loading') return COPY.empty
  return COPY[props.variant]
}
</script>

<template>
  <section
    v-if="variant === 'loading'"
    class="state state--loading"
    :class="{ 'state--compact': compact }"
    role="status"
    aria-live="polite"
  >
    <span class="gf-visually-hidden">正在加载数据</span>
    <div class="skeleton" aria-hidden="true">
      <div class="skeleton__head" />
      <div v-for="row in rows" :key="row" class="skeleton__row">
        <span class="skeleton__cell skeleton__cell--wide" />
        <span class="skeleton__cell" />
        <span class="skeleton__cell skeleton__cell--short" />
      </div>
    </div>
  </section>

  <section v-else class="state" :class="{ 'state--compact': compact }">
    <div class="state__head">
      <span class="state__icon" :class="`state__icon--${variant}`" aria-hidden="true">
        <AppIcon :name="copy().icon" :size="18" />
      </span>
      <h2 class="state__title">{{ title || copy().title }}</h2>
    </div>
    <p class="state__reason">{{ reason || copy().reason }}</p>
    <p class="state__next">{{ next || copy().next }}</p>
    <button
      v-if="showRetry && variant !== 'forbidden'"
      type="button"
      class="gf-btn gf-btn--sm state__retry"
      @click="emit('retry')"
    >
      <AppIcon :name="actionIcon" :size="14" />
      {{ retryLabel || copy().retry }}
    </button>
  </section>
</template>

<style scoped>
.state {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  width: 100%;
  max-width: 760px;
  padding: var(--gf-space-2xl);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.state--compact {
  padding: var(--gf-space-lg);
}

.state__head {
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
}

.state__icon {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--gf-control-height);
  height: var(--gf-control-height);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
}

.state__icon--error {
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.state__icon--forbidden {
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.state__icon--empty {
  background-color: var(--gf-color-neutral-bg);
  color: var(--gf-color-neutral);
}

.state__title {
  font-size: var(--gf-text-title);
  line-height: var(--gf-leading-title);
  letter-spacing: var(--gf-tracking-title);
}

.state__reason,
.state__next {
  max-width: 62ch;
  color: var(--gf-color-ink-secondary);
}

.state__next {
  color: var(--gf-color-ink);
}

.state__retry {
  margin-top: var(--gf-space-sm);
}

.state--loading {
  padding: var(--gf-space-lg);
}

.skeleton {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  width: 100%;
}

.skeleton__head {
  height: var(--gf-table-row-height);
  width: 34%;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
  animation: gf-skeleton-pulse 1.6s var(--gf-ease-in-out) infinite;
}

.skeleton__row {
  display: flex;
  gap: var(--gf-space-md);
  height: var(--gf-table-row-height);
  align-items: center;
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.skeleton__cell {
  height: 10px;
  width: 18%;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
  animation: gf-skeleton-pulse 1.6s var(--gf-ease-in-out) infinite;
}

.skeleton__cell--wide {
  width: 46%;
}

.skeleton__cell--short {
  width: 10%;
}

@keyframes gf-skeleton-pulse {
  0%,
  100% {
    opacity: 0.55;
  }
  50% {
    opacity: 1;
  }
}
</style>
