<script setup lang="ts">
import { computed, ref } from 'vue'

import AppIcon from '../AppIcon.vue'
import CalendarDialog from './CalendarDialog.vue'

const props = withDefaults(
  defineProps<{
    start: string | null
    end: string | null
    min?: string | null
    disabled?: boolean
    invalid?: boolean
    describedby?: string
  }>(),
  { min: null, disabled: false, invalid: false, describedby: undefined },
)

const emit = defineEmits<{
  (event: 'update:start', value: string | null): void
  (event: 'update:end', value: string | null): void
  (event: 'clear'): void
}>()

const open = ref(false)

const label = computed(() => {
  if (!props.start || !props.end) return '选择档期'
  const total =
    Math.round(
      (Date.parse(props.end + 'T00:00:00') - Date.parse(props.start + 'T00:00:00')) / 86_400_000,
    ) + 1
  return props.start + ' → ' + props.end + ' · 共 ' + total + ' 天'
})

function onApply(payload: { start: string; end: string }): void {
  emit('update:start', payload.start)
  emit('update:end', payload.end)
  open.value = false
}

function onClear(): void {
  emit('update:start', null)
  emit('update:end', null)
  emit('clear')
}
</script>

<template>
  <div class="range">
    <button
      type="button"
      class="gf-input range__field"
      :class="{ 'is-invalid': invalid }"
      :disabled="disabled"
      :aria-describedby="describedby"
      :aria-haspopup="'dialog'"
      :aria-expanded="open"
      @click="open = true"
    >
      <AppIcon name="calendar" :size="16" class="range__icon" />
      <span class="range__text" :class="{ 'is-placeholder': !start || !end }">{{ label }}</span>
      <AppIcon name="chevron-down" :size="14" class="range__chevron" />
    </button>

    <CalendarDialog
      v-model="open"
      :start="start"
      :end="end"
      :min="min"
      @apply="onApply"
      @clear="onClear"
    />
  </div>
</template>

<style scoped>
.range {
  width: 100%;
}

.range__field {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  width: 100%;
  text-align: left;
  cursor: pointer;
}

.range__field:disabled {
  cursor: not-allowed;
}

.range__text {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-variant-numeric: tabular-nums;
}

.range__text.is-placeholder {
  color: var(--gf-color-ink-secondary);
}

.range__icon,
.range__chevron {
  flex: none;
  color: var(--gf-color-ink-secondary);
}
</style>
