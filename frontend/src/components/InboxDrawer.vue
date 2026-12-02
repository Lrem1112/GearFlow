<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from './AppIcon.vue'
import Drawer from './Drawer.vue'
import StatePanel from './StatePanel.vue'
import StatusBadge from './StatusBadge.vue'
import { listInbox } from '@/api'
import type { ApiError } from '@/api'
import { useResource } from '@/composables/useResource'
import { useUiStore } from '@/stores/ui'
import type { InboxItem } from '@/types/entities'
import { INBOX_KIND_LABELS, INBOX_KIND_TONE } from '@/types/labels'
import type { StateVariant } from '@/types/ui'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ (event: 'update:modelValue', value: boolean): void }>()

const router = useRouter()
const ui = useUiStore()
const { data, error, pending, skeleton, empty, load, retry } = useResource(listInbox)

const items = computed<InboxItem[]>(() => data.value ?? [])
const open = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const groups = computed(() => {
  const map = new Map<string, { project: string; projectId: string; items: InboxItem[] }>()
  for (const item of items.value) {
    const group = map.get(item.project_id)
    if (group) group.items.push(item)
    else
      map.set(item.project_id, {
        project: item.project_name,
        projectId: item.project_id,
        items: [item],
      })
  }
  return [...map.values()]
})

const description = computed(() => {
  if (pending.value) return '正在读取待确认事项…'
  return `待你确认的调配、遗失与受阻预约提醒 · ${items.value.length} 条`
})

/** Demo overrides carry operator-facing text; screens show a user-facing reason instead. */
function errorReason(error: ApiError | null): string {
  if (!error) return ''
  if (error.code === 'DEMO_ERROR') return '服务暂时不可用，请稍后重试。'
  if (error.code === 'DEMO_FORBIDDEN') return '当前账号无权访问该页。'
  return error.message
}

const errorVariant = computed<StateVariant>(() =>
  error.value?.code === 'FORBIDDEN' || error.value?.code === 'DEMO_FORBIDDEN' ? 'forbidden' : 'error',
)

const showEmpty = computed(() => ui.mode === 'empty' || (empty.value && !pending.value))

watch(
  () => props.modelValue,
  (value) => {
    if (value) void load()
  },
)

function goConfirm(item: InboxItem): void {
  open.value = false
  if (item.kind === 'reservation_disrupted') {
    void router.push({ path: '/projects', query: { id: item.project_id, tab: 'lines' } })
    return
  }
  const query: Record<string, string> = { id: item.project_id }
  if (item.line_id) query.confirm = item.line_id
  void router.push({ path: '/projects', query })
}

function goProjects(): void {
  open.value = false
  void router.push('/projects')
}
</script>

<template>
  <Drawer v-model="open" title="收件箱" :description="description" width="420px">
    <template v-if="pending || ui.mode === 'loading'">
      <StatePanel v-if="skeleton" variant="loading" :rows="4" compact />
      <div v-else class="inbox__waiting" aria-live="polite" />
    </template>

    <StatePanel
      v-else-if="error"
      :variant="errorVariant"
      :reason="errorReason(error)"
      :next="
        errorVariant === 'forbidden'
          ? '收件箱只对项目负责人开放；请使用项目负责人账号登录。'
          : '重试一次；若仍失败，请稍后再试。'
      "
      @retry="retry"
    />

    <StatePanel
      v-else-if="showEmpty"
      variant="empty"
      title="没有待你确认的事项"
      reason="调配 / 增补确认、遗失关闭确认与受阻预约提醒都会出现在这里。"
      next="去项目工作台查看申请进度。"
      :show-retry="false"
    />

    <div v-else class="inbox">
      <section v-for="group in groups" :key="group.projectId" class="inbox__group">
        <header class="inbox__group-head">
          <h3 class="inbox__group-title">{{ group.project }}</h3>
          <span class="inbox__group-meta gf-mono">{{ group.projectId }}</span>
        </header>
        <ul class="inbox__list">
          <li v-for="item in group.items" :key="item.inbox_id" class="inbox__item">
            <div class="inbox__item-head">
              <StatusBadge :tone="INBOX_KIND_TONE[item.kind]" :label="INBOX_KIND_LABELS[item.kind]" size="sm" />
              <span class="inbox__time gf-num">{{ formatDateTime(item.created_at) }}</span>
            </div>
            <p class="inbox__summary">{{ item.summary }}</p>
            <p class="inbox__detail">{{ item.detail }}</p>
            <div class="inbox__actions">
              <span v-if="item.asset_code" class="gf-code-chip">{{ item.asset_code }}</span>
              <button type="button" class="gf-btn gf-btn--sm gf-btn--primary" @click="goConfirm(item)">
                {{ item.kind === 'reservation_disrupted' ? '去查看' : '去确认' }}
                <AppIcon name="arrow-right" :size="14" />
              </button>
            </div>
          </li>
        </ul>
      </section>
    </div>

    <template #footer>
      <span class="gf-hint">待你确认的调配、遗失与受阻预约提醒都会汇总在这里</span>
      <button type="button" class="gf-btn gf-btn--sm" @click="goProjects">项目工作台</button>
    </template>
  </Drawer>
</template>

<style scoped>
.inbox__waiting {
  min-height: 120px;
}

.inbox {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xl);
}

.inbox__group-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  padding-bottom: var(--gf-space-sm);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.inbox__group-title {
  font-size: var(--gf-text-title);
  line-height: var(--gf-leading-title);
  letter-spacing: var(--gf-tracking-title);
}

.inbox__group-meta {
  color: var(--gf-color-ink-secondary);
}

.inbox__list {
  display: flex;
  flex-direction: column;
}

.inbox__item {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md) 0;
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.inbox__item:last-child {
  border-bottom: 0;
}

.inbox__item-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.inbox__time {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.inbox__summary {
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink);
}

.inbox__detail {
  color: var(--gf-color-ink-secondary);
}

.inbox__actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  margin-top: var(--gf-space-xs);
}
</style>
