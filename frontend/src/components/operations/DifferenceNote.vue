<script setup lang="ts">
import { isSubmitEnter } from './imeEnter'

/**
 * Inline difference note. Enter folds the editor away, Shift+Enter keeps the
 * newline, and a composing Enter (Chinese IME candidate commit) is ignored so
 * confirming a candidate never closes the field mid-word.
 *
 * 05 Flow 3 has two branches for a mismatch: the line stays 「待出库」, or the
 * lead accepts the difference and the note is written into the handover record.
 * The accept switch picks the branch; the parent persists the note only when it
 * is on.
 */
const props = withDefaults(
  defineProps<{
    modelValue: string
    label: string
    fieldId: string
    placeholder?: string
    disabled?: boolean
    accepted?: boolean
    acceptLabel?: string
  }>(),
  {
    placeholder: '例如：机身编号与清单不符，本次暂不出库',
    disabled: false,
    accepted: false,
    acceptLabel: '负责人已接受差异，本次仍出库（备注写入交接记录）',
  },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: string): void
  (event: 'update:accepted', value: boolean): void
  (event: 'close'): void
}>()

function onInput(event: Event): void {
  emit('update:modelValue', (event.target as HTMLTextAreaElement).value)
}

function onKeydown(event: KeyboardEvent): void {
  if (props.disabled) return
  if (isSubmitEnter(event)) {
    event.preventDefault()
    emit('close')
  }
}

function onAccept(event: Event): void {
  emit('update:accepted', (event.target as HTMLInputElement).checked)
}
</script>

<template>
  <div class="dn">
    <label class="gf-label" :for="fieldId">{{ label }}</label>
    <textarea
      :id="fieldId"
      class="gf-textarea dn__input"
      :value="modelValue"
      rows="2"
      :placeholder="placeholder"
      :disabled="disabled"
      @input="onInput"
      @keydown="onKeydown"
    />
    <label class="dn__accept">
      <input type="checkbox" :checked="accepted" :disabled="disabled" @change="onAccept" />
      <span>{{ acceptLabel }}</span>
    </label>
    <p class="gf-hint">
      Enter 收起 · Shift+Enter 换行 ·
      {{ accepted ? '差异备注会写入该件的出库交接记录，可在归还验收台只读查验。' : '不勾选时该件本次保持「待出库」。' }}
    </p>
  </div>
</template>

<style scoped>
.dn {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.dn__input {
  min-height: 56px;
}

.dn__accept {
  display: inline-flex;
  align-items: flex-start;
  gap: var(--gf-space-xs);
  font-size: var(--gf-text-micro);
  line-height: 1.45;
  color: var(--gf-color-ink-secondary);
  cursor: pointer;
}

.dn__accept input {
  flex: none;
  width: 16px;
  height: 16px;
  margin: 1px 0 0;
  accent-color: var(--gf-color-primary);
}

@media (max-width: 767px) {
  .dn__accept {
    min-height: var(--gf-control-height-touch);
    align-items: center;
  }

  .dn__accept input {
    width: 18px;
    height: 18px;
    margin-top: 0;
  }
}
</style>
