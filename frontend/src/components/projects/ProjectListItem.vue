<script setup lang="ts">
import StatusBadge from '@/components/StatusBadge.vue'
import type { BorrowRequest, Project } from '@/types/entities'
import {
  PROJECT_STATUS_LABELS,
  PROJECT_STATUS_TONE,
  REQUEST_STATUS_LABELS,
  REQUEST_STATUS_TONE,
  REQUEST_TYPE_LABELS,
} from '@/types/labels'
import { formatDateRange } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    project: Project
    request: BorrowRequest | null
    roleLabel: string
    selected: boolean
    archived?: boolean
  }>(),
  { archived: false },
)

const emit = defineEmits<{ (event: 'select', projectId: string): void }>()
</script>

<template>
  <button
    type="button"
    class="item"
    :class="{ 'is-selected': selected, 'is-archived': archived }"
    :aria-current="selected ? 'true' : undefined"
    @click="emit('select', project.project_id)"
  >
    <span class="item__top">
      <span class="item__name">{{ project.name }}</span>
      <span class="item__role">{{ roleLabel }}</span>
    </span>
    <span class="item__codes">
      <span class="gf-mono">{{ project.project_code }}</span>
      <span class="item__dates gf-num">{{ formatDateRange(project.planned_start, project.planned_end) }}</span>
    </span>
    <span class="item__badges">
      <StatusBadge
        :tone="PROJECT_STATUS_TONE[project.project_status]"
        :label="PROJECT_STATUS_LABELS[project.project_status]"
        size="sm"
      />
      <StatusBadge
        v-if="request"
        :tone="REQUEST_STATUS_TONE[request.request_status]"
        :label="`${REQUEST_STATUS_LABELS[request.request_status]} · ${REQUEST_TYPE_LABELS[request.request_type]}`"
        size="sm"
      />
      <span v-else class="item__no-request">无申请</span>
    </span>
  </button>
</template>

<style scoped>
.item {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  width: 100%;
  padding: var(--gf-space-md);
  border: 0;
  border-radius: var(--gf-radius-sm);
  background-color: transparent;
  color: var(--gf-color-ink);
  text-align: left;
  transition: background-color var(--gf-duration-fast) var(--gf-ease-out);
}

.item:hover {
  background-color: var(--gf-color-surface-soft);
}

.item {
  position: relative;
}

.item.is-selected {
  background-color: var(--gf-color-primary-subtle);
}

.item.is-selected::before {
  content: '';
  position: absolute;
  top: 50%;
  left: 0;
  width: 2px;
  height: 22px;
  transform: translateY(-50%);
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-primary);
}

.item.is-archived {
  color: var(--gf-color-ink-secondary);
}

.item__top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.item__name {
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-semibold);
  line-height: var(--gf-leading-title);
  overflow-wrap: anywhere;
}

.item__role {
  flex: none;
  padding: 2px var(--gf-space-xs);
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
  line-height: var(--gf-leading-badge);
  white-space: nowrap;
}

.item.is-selected .item__role {
  border-color: var(--gf-color-hairline-strong);
}

.item__codes {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  color: var(--gf-color-ink-secondary);
}

.item__dates {
  font-size: var(--gf-text-badge);
  white-space: nowrap;
}

.item__badges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-xs);
}

.item__no-request {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-muted);
}
</style>
