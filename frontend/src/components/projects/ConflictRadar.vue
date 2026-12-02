<script setup lang="ts">
import { computed } from 'vue'

import StatusBadge from '@/components/StatusBadge.vue'

interface ConflictHit {
  instanceId: string
  assetCode: string
  projectName: string
  kind: string
  start: string
  end: string
  earliest: string
}

const props = defineProps<{
  conflicts: ConflictHit[]
  selectedCount: number
  datesValid: boolean
  dateLabel: string
}>()

const badgeTone = computed(() => {
  if (props.selectedCount === 0 || !props.datesValid) return 'neutral'
  return props.conflicts.length > 0 ? 'danger' : 'success'
})

const badgeLabel = computed(() => {
  if (props.selectedCount === 0) return '待检查'
  if (!props.datesValid) return '待检查'
  return props.conflicts.length > 0 ? `${props.conflicts.length} 处冲突` : '零冲突'
})
</script>

<template>
  <section class="radar" aria-labelledby="radar-title">
    <header class="radar__head">
      <div class="radar__heading">
        <h2 id="radar-title" class="gf-section-title">冲突雷达</h2>
      </div>
      <StatusBadge :tone="badgeTone" :label="badgeLabel" />
    </header>

    <p v-if="selectedCount === 0" class="radar__hint">
      勾选设备后在这里检查档期重叠。
    </p>
    <p v-else-if="!datesValid" class="radar__hint">
      先填写合法的档期，再检查冲突。
    </p>
    <p v-else-if="conflicts.length === 0" class="radar__ok">
      已选 {{ selectedCount }} 个实例在 {{ dateLabel }} 无重叠占用。
    </p>
    <ul v-else class="radar__list">
      <li
        v-for="conflict in conflicts"
        :key="`${conflict.instanceId}-${conflict.projectName}-${conflict.start}`"
        class="radar__item"
      >
        <div class="radar__item-head">
          <span class="gf-code-chip">{{ conflict.assetCode }}</span>
          <StatusBadge tone="danger" :label="conflict.kind" size="sm" />
        </div>
        <p class="radar__line">占用项目：{{ conflict.projectName }}</p>
        <p class="radar__line gf-num">
          重叠区间：{{ conflict.start }} → {{ conflict.end }}
        </p>
        <p class="radar__line gf-num">最早可避开：{{ conflict.earliest }} 起</p>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.radar {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
}

.radar__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-md);
}

.radar__heading {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.radar__hint {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.radar__ok {
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-success-bg);
  color: var(--gf-color-success-ink);
  font-size: var(--gf-text-micro);
}

.radar__list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.radar__item {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-danger-bg);
}

.radar__item-head {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  margin-bottom: var(--gf-space-xs);
}

.radar__line {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  overflow-wrap: anywhere;
}
</style>
