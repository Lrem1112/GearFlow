<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import Drawer from '@/components/Drawer.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import type { AssetView, BorrowLineView } from '@/types/entities'
import { CATEGORY_LABELS, PHYSICAL_STATUS_LABELS, PHYSICAL_STATUS_TONE } from '@/types/labels'

/**
 * P3 reallocation picker. Picking a replacement calls requestChange(lineId, instanceId)
 * in the parent and then hands over to P8 (no new route).
 */
const props = withDefaults(
  defineProps<{
    modelValue: boolean
    line: BorrowLineView | null
    candidates: AssetView[]
    busy?: boolean
  }>(),
  { busy: false },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'select', instanceId: string): void
}>()

const selected = ref<string | null>(null)

const open = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

watch(
  () => [props.modelValue, props.line?.line_id] as const,
  () => {
    selected.value = null
  },
)

const categoryLabel = computed(() =>
  props.line ? CATEGORY_LABELS[props.line.asset.category_code] : '',
)

function sameType(candidate: AssetView): boolean {
  return props.line !== null && candidate.type_id === props.line.asset.type_id
}
</script>

<template>
  <Teleport to="body">
    <Drawer
      v-model="open"
      title="调配实例"
      :description="line ? `${line.asset.asset_code} · ${line.asset.type_name} · 档期 ${line.planned_start} → ${line.planned_end}` : ''"
      width="480px"
    >
      <template v-if="line">
        <section class="realloc__current" aria-labelledby="realloc-current-title">
          <h3 id="realloc-current-title" class="realloc__section-title">当前实例</h3>
          <dl class="realloc__facts">
            <div class="realloc__fact">
              <dt>资产编号</dt>
              <dd><span class="gf-code-chip">{{ line.asset.asset_code }}</span></dd>
            </div>
            <div class="realloc__fact">
              <dt>型号</dt>
              <dd>{{ line.asset.type_name }}</dd>
            </div>
            <div class="realloc__fact">
              <dt>类别</dt>
              <dd>{{ categoryLabel }}</dd>
            </div>
            <div class="realloc__fact">
              <dt>物理状态</dt>
              <dd>
                <StatusBadge
                  size="sm"
                  :tone="PHYSICAL_STATUS_TONE[line.asset.physical_status]"
                  :label="PHYSICAL_STATUS_LABELS[line.asset.physical_status]"
                />
              </dd>
            </div>
          </dl>
        </section>

        <p class="realloc__note">
          调配只更换实例、不改档期。提交后本行转「待负责人确认」、核查结果重置为「未核查」；负责人接受或拒绝后都回到「待核查」，需重新核查。
          同类别可用实例可能已被其他项目预约：若与本行档期重叠，本批门禁会标红并阻止批准。
        </p>

        <section class="realloc__candidates" aria-labelledby="realloc-candidates-title">
          <h3 id="realloc-candidates-title" class="realloc__section-title">
            同类别「可使用」实例（{{ candidates.length }}）
          </h3>

          <StatePanel
            v-if="candidates.length === 0"
            variant="empty"
            compact
            title="同类别暂无可用实例"
            reason="除当前实例外，本类别没有处于「可使用」的实例，无法调配。"
            next="可驳回本批并在理由中说明；或让负责人改期后重提。"
            :show-retry="false"
          />

          <fieldset v-else class="realloc__fieldset">
            <legend class="gf-visually-hidden">选择替代实例</legend>
            <label
              v-for="candidate in candidates"
              :key="candidate.instance_id"
              class="realloc__option"
              :class="{ 'is-selected': selected === candidate.instance_id }"
            >
              <input
                v-model="selected"
                class="realloc__radio"
                type="radio"
                name="realloc-candidate"
                :value="candidate.instance_id"
              />
              <span class="realloc__option-body">
                <span class="realloc__option-head">
                  <span class="gf-code-chip">{{ candidate.asset_code }}</span>
                  <StatusBadge
                    size="sm"
                    :tone="PHYSICAL_STATUS_TONE[candidate.physical_status]"
                    :label="PHYSICAL_STATUS_LABELS[candidate.physical_status]"
                  />
                  <span v-if="sameType(candidate)" class="realloc__tag">同型号</span>
                </span>
                <span class="realloc__option-model">{{ candidate.type_name }}</span>
                <span class="realloc__option-meta">
                  储位 {{ candidate.storage_location }} · 成色 {{ candidate.condition }}
                </span>
              </span>
            </label>
          </fieldset>
        </section>
      </template>

      <template #footer>
        <span class="gf-hint">
          {{ selected ? '提交后转入负责人确认，由设备负责人接受或拒绝' : '先选择一个替代实例' }}
        </span>
        <div class="realloc__foot-actions">
          <button type="button" class="gf-btn gf-btn--sm" :disabled="busy" @click="open = false">
            取消
          </button>
          <button
            type="button"
            class="gf-btn gf-btn--sm gf-btn--primary"
            :disabled="busy || !selected"
            @click="selected && emit('select', selected)"
          >
            {{ busy ? '提交中…' : '提交调配' }}
          </button>
        </div>
      </template>
    </Drawer>
  </Teleport>
</template>

<style scoped>
.realloc__current,
.realloc__candidates {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.realloc__section-title {
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink-secondary);
  letter-spacing: var(--gf-tracking-badge);
}

.realloc__facts {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.realloc__fact {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-md);
}

.realloc__fact dt {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.realloc__fact dd {
  margin: 0;
  text-align: right;
}

.realloc__note {
  margin: var(--gf-space-lg) 0;
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  line-height: 1.5;
}

.realloc__fieldset {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  margin: 0;
  padding: 0;
  border: 0;
}

.realloc__option {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
  cursor: pointer;
}

.realloc__option:hover {
  background-color: var(--gf-color-surface-soft);
}

.realloc__option.is-selected {
  border-color: var(--gf-color-primary);
  background-color: var(--gf-color-primary-subtle);
}

.realloc__radio {
  margin: 2px 0 0;
  accent-color: var(--gf-color-primary);
}

.realloc__option-body {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.realloc__option-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.realloc__tag {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-success-ink);
  background-color: var(--gf-color-success-bg);
  border-radius: var(--gf-radius-xs);
  padding: 1px 5px;
}

.realloc__option-model {
  font-weight: var(--gf-weight-medium);
  color: var(--gf-color-ink);
}

.realloc__option-meta {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.realloc__foot-actions {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
}
</style>
