<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import ActionDialog from '@/components/review/ActionDialog.vue'

export type DeviceLifecycleKind = 'repair' | 'internal_damage' | 'damage_scrap' | 'obsolete'

const props = withDefaults(
  defineProps<{
    kind: DeviceLifecycleKind | null
    assetCode: string
    typeName: string
    pendingReservations?: number
    note: string
    confirmed: boolean
    busy: boolean
    error: string
    inputId?: string
    showDescriptions?: boolean
  }>(),
  { pendingReservations: 0, inputId: 'device-lifecycle-note', showDescriptions: true },
)

const emit = defineEmits<{
  (event: 'update:kind', value: DeviceLifecycleKind | null): void
  (event: 'update:note', value: string): void
  (event: 'update:confirmed', value: boolean): void
  (event: 'confirm'): void
}>()

// Keep the last non-null kind while closing so the dialog does not flash the fallback branch.
const displayKind = ref<DeviceLifecycleKind>('repair')
watch(
  () => props.kind,
  (next) => {
    if (next) displayKind.value = next
  },
  { immediate: true },
)

const title = computed(() => {
  switch (displayKind.value) {
    case 'repair':
      return '登记维修完成'
    case 'internal_damage':
      return '库内损坏登记'
    case 'damage_scrap':
      return '确认损坏报废'
    case 'obsolete':
      return '确认非损坏性淘汰'
  }
})

const confirmLabel = computed(() => {
  switch (displayKind.value) {
    case 'repair':
      return '确认维修完成'
    case 'internal_damage':
      return '确认转待维修'
    case 'damage_scrap':
      return '确认损坏报废'
    case 'obsolete':
      return '确认永久淘汰'
  }
})

const tone = computed<'primary' | 'danger'>(() =>
  displayKind.value === 'damage_scrap' || displayKind.value === 'obsolete' ? 'danger' : 'primary',
)

const noteLabel = computed(() => {
  if (!props.showDescriptions) return '说明或原因（必填）'
  switch (displayKind.value) {
    case 'repair':
      return '维修说明（必填）'
    case 'internal_damage':
      return '损坏情况描述（必填）'
    default:
      return '原因说明（必填）'
  }
})
function onToggle(value: boolean): void {
  if (!value) emit('update:kind', null)
}
</script>

<template>
  <ActionDialog
    :model-value="kind !== null"
    :title="title"
    :description="assetCode ? `${assetCode} · ${typeName}` : ''"
    :confirm-label="confirmLabel"
    :tone="tone"
    :busy="busy"
    @update:model-value="onToggle"
    @confirm="emit('confirm')"
  >
    <p v-if="showDescriptions" class="gf-hint">
      <template v-if="displayKind === 'repair'">
        确认实物已回库、可正常使用后，设备转「可使用」；若有受阻预约需另行逐笔复核放行。
      </template>
      <template v-else-if="displayKind === 'internal_damage'">
        适用于在库核实损坏但无未结束出库交接的设备：登记后转「待维修」，不伪造借还记录。
      </template>
      <template v-else-if="displayKind === 'obsolete'">
        该设备仍可使用，确认非损坏性淘汰？淘汰后转「已弃用」，编号永久保留、不可复用。
      </template>
      <template v-else>
        确认待维修设备无法修复后执行损坏报废，转「已弃用」，编号保留、历史不可改。
      </template>
    </p>
    <p v-if="displayKind !== 'repair' && pendingReservations > 0" class="gf-hint lifecycle__warn">
      该设备还有 {{ pendingReservations }} 笔未出库的有效预约：状态变更后将自动标记为受阻并通知项目负责人协调。
    </p>
    <div class="gf-field">
      <label class="gf-label" :for="inputId">{{ noteLabel }}</label>
      <textarea
        :id="inputId"
        :value="note"
        class="gf-textarea"
        rows="3"
        placeholder="例如：更换 HDMI 接口后功能正常 / 盘库发现卡槽异常 / 设备老旧淘汰"
        @input="emit('update:note', ($event.target as HTMLTextAreaElement).value)"
      />
    </div>
    <label v-if="displayKind === 'obsolete'" class="gf-check lifecycle__confirm">
      <input
        type="checkbox"
        :checked="confirmed"
        @change="emit('update:confirmed', ($event.target as HTMLInputElement).checked)"
      />
      <span>我已确认该在库设备非损坏性淘汰，且编号永久保留不再复用</span>
    </label>
    <p v-if="error" class="gf-invalid" role="alert">{{ error }}</p>
  </ActionDialog>
</template>

<style scoped>
.lifecycle__warn {
  color: var(--gf-color-warning-ink);
}

.lifecycle__confirm {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}
</style>
