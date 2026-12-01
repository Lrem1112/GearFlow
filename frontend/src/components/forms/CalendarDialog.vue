<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'

import AppIcon from '../AppIcon.vue'

/**
 * Range calendar in a native dialog. Dates are ISO strings (YYYY-MM-DD); the
 * picker never accepts typed input, so the only way in is a real date click or
 * keyboard selection.
 */
const props = withDefaults(
  defineProps<{
    modelValue: boolean
    start: string | null
    end: string | null
    min?: string | null
    title?: string
  }>(),
  { min: null, title: '选择档期' },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'apply', payload: { start: string; end: string }): void
}>()

const WEEK = ['一', '二', '三', '四', '五', '六', '日']
const WEEKDAY_LABEL = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']

const dialogRef = ref<HTMLDialogElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)
const gridRef = ref<HTMLElement | null>(null)
let pointerDownOutside = false

const view = ref({ year: 2026, month: 11 })
const draftStart = ref<string | null>(null)
const draftEnd = ref<string | null>(null)
const focused = ref('')

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

function toIso(year: number, month: number, day: number): string {
  return year + '-' + pad(month) + '-' + pad(day)
}

function parts(iso: string): { year: number; month: number; day: number } {
  const [year, month, day] = iso.split('-').map(Number)
  return { year: year ?? 2026, month: month ?? 1, day: day ?? 1 }
}

function todayIso(): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date())
}

function shiftIso(iso: string, days: number): string {
  const { year, month, day } = parts(iso)
  const date = new Date(year, month - 1, day + days)
  return toIso(date.getFullYear(), date.getMonth() + 1, date.getDate())
}

function weekdayIndex(iso: string): number {
  const { year, month, day } = parts(iso)
  return (new Date(year, month - 1, day).getDay() + 6) % 7
}

const days = computed(() => {
  const { year, month } = view.value
  const lead = (new Date(year, month - 1, 1).getDay() + 6) % 7
  const list: Array<{ iso: string; day: number; inMonth: boolean; disabled: boolean }> = []
  for (let index = 0; index < 42; index += 1) {
    const date = new Date(year, month - 1, 1 - lead + index)
    const iso = toIso(date.getFullYear(), date.getMonth() + 1, date.getDate())
    list.push({
      iso,
      day: date.getDate(),
      inMonth: date.getMonth() === month - 1,
      disabled: Boolean(props.min && iso < props.min),
    })
  }
  return list
})

const summary = computed(() => {
  if (!draftStart.value) return '先选开始日期'
  const end = draftEnd.value ?? draftStart.value
  const total =
    Math.round(
      (Date.parse(end + 'T00:00:00') - Date.parse(draftStart.value + 'T00:00:00')) / 86_400_000,
    ) + 1
  return draftStart.value + ' → ' + end + ' · 共 ' + total + ' 天'
})

function isSelected(iso: string): boolean {
  return iso === draftStart.value || iso === draftEnd.value
}

function isInRange(iso: string): boolean {
  if (!draftStart.value || !draftEnd.value) return false
  return iso > draftStart.value && iso < draftEnd.value
}

function isToday(iso: string): boolean {
  return iso === todayIso()
}

function dayLabel(iso: string): string {
  const { year, month, day } = parts(iso)
  return year + '年' + month + '月' + day + '日 ' + WEEKDAY_LABEL[new Date(year, month - 1, day).getDay()]
}

function pick(iso: string): void {
  if (draftStart.value && !draftEnd.value) {
    if (iso < draftStart.value) {
      draftEnd.value = draftStart.value
      draftStart.value = iso
    } else {
      draftEnd.value = iso
    }
  } else {
    draftStart.value = iso
    draftEnd.value = null
  }
  focused.value = iso
}

function clear(): void {
  draftStart.value = null
  draftEnd.value = null
  focused.value = todayIso()
}

function apply(): void {
  if (!draftStart.value) return
  emit('apply', { start: draftStart.value, end: draftEnd.value ?? draftStart.value })
  requestClose()
}

function shiftView(delta: number): void {
  const date = new Date(view.value.year, view.value.month - 1 + delta, 1)
  view.value = { year: date.getFullYear(), month: date.getMonth() + 1 }
}

function focusDay(iso: string): void {
  focused.value = iso
  const { year, month } = parts(iso)
  view.value = { year, month }
  void nextTick(() => {
    gridRef.value?.querySelector<HTMLElement>('[data-iso="' + iso + '"]')?.focus()
  })
}

function onKeydown(event: KeyboardEvent): void {
  const current = focused.value || todayIso()
  let next = current
  switch (event.key) {
    case 'ArrowLeft':
      next = shiftIso(current, -1)
      break
    case 'ArrowRight':
      next = shiftIso(current, 1)
      break
    case 'ArrowUp':
      next = shiftIso(current, -7)
      break
    case 'ArrowDown':
      next = shiftIso(current, 7)
      break
    case 'Home':
      next = shiftIso(current, -weekdayIndex(current))
      break
    case 'End':
      next = shiftIso(current, 6 - weekdayIndex(current))
      break
    case 'PageUp':
      next = shiftIso(current, -28)
      break
    case 'PageDown':
      next = shiftIso(current, 28)
      break
    case 'Enter':
    case ' ':
      event.preventDefault()
      pick(current)
      return
    default:
      return
  }
  event.preventDefault()
  focusDay(next)
}

function lockMain(locked: boolean): void {
  const main = document.getElementById('main')
  if (!main) return
  main.classList.toggle('is-locked', locked)
}

function open(): void {
  const dialog = dialogRef.value
  if (!dialog || dialog.open) return
  const base = props.start ?? props.min ?? todayIso()
  const { year, month } = parts(base)
  view.value = { year, month }
  draftStart.value = props.start
  draftEnd.value = props.end
  focused.value = props.start ?? props.min ?? todayIso()
  dialog.showModal()
  lockMain(true)
  void nextTick(() => {
    gridRef.value?.querySelector<HTMLElement>('[data-iso="' + focused.value + '"]')?.focus()
  })
}

function close(): void {
  const dialog = dialogRef.value
  if (dialog?.open) dialog.close()
}

function requestClose(): void {
  emit('update:modelValue', false)
}

function isOutsidePanel(event: PointerEvent): boolean {
  const panel = panelRef.value
  if (!panel) return false
  const rect = panel.getBoundingClientRect()
  return (
    event.clientX < rect.left ||
    event.clientX > rect.right ||
    event.clientY < rect.top ||
    event.clientY > rect.bottom
  )
}

function onPointerDown(event: PointerEvent): void {
  pointerDownOutside = isOutsidePanel(event)
}

function onPointerUp(event: PointerEvent): void {
  const shouldClose = pointerDownOutside && isOutsidePanel(event)
  pointerDownOutside = false
  if (shouldClose) requestClose()
}

function onNativeClose(): void {
  lockMain(false)
  if (props.modelValue) emit('update:modelValue', false)
}

watch(
  () => props.modelValue,
  (value) => {
    if (value) open()
    else close()
  },
)
</script>

<template>
  <dialog
    ref="dialogRef"
    class="cal"
    :aria-label="title"
    @pointerdown="onPointerDown"
    @pointerup="onPointerUp"
    @close="onNativeClose"
  >
    <section ref="panelRef" class="cal__panel">
      <header class="cal__head">
        <button type="button" class="gf-icon-btn" aria-label="上个月" @click="shiftView(-1)">
          <AppIcon name="chevron-right" :size="18" class="cal__prev" />
        </button>
        <p class="cal__title">{{ view.year }} 年 {{ view.month }} 月</p>
        <button type="button" class="gf-icon-btn" aria-label="下个月" @click="shiftView(1)">
          <AppIcon name="chevron-right" :size="18" />
        </button>
        <button type="button" class="gf-icon-btn cal__close" aria-label="关闭" @click="requestClose">
          <AppIcon name="close" :size="18" />
        </button>
      </header>

      <div class="cal__week" aria-hidden="true">
        <span v-for="week in WEEK" :key="week">{{ week }}</span>
      </div>

      <div ref="gridRef" class="cal__grid" role="group" aria-label="日期" @keydown="onKeydown">
        <button
          v-for="day in days"
          :key="day.iso"
          type="button"
          class="cal__day"
          :class="{
            'is-out': !day.inMonth,
            'is-selected': isSelected(day.iso),
            'is-range': isInRange(day.iso),
            'is-today': isToday(day.iso),
          }"
          :disabled="day.disabled"
          :tabindex="day.iso === focused ? 0 : -1"
          :data-iso="day.iso"
          :aria-label="dayLabel(day.iso)"
          :aria-pressed="isSelected(day.iso)"
          @click="pick(day.iso)"
        >
          {{ day.day }}
        </button>
      </div>

      <footer class="cal__foot">
        <p class="cal__summary">{{ summary }}</p>
        <div class="cal__actions">
          <button type="button" class="gf-btn gf-btn--sm" @click="clear">清除</button>
          <button
            type="button"
            class="gf-btn gf-btn--sm gf-btn--primary"
            :disabled="!draftStart"
            @click="apply"
          >
            确定
          </button>
        </div>
      </footer>
    </section>
  </dialog>
</template>

<style scoped>
.cal {
  position: fixed;
  inset: 0;
  width: 100%;
  max-width: none;
  height: 100dvh;
  max-height: 100dvh;
  margin: 0;
  padding: 0;
  border: 0;
  background-color: transparent;
  overscroll-behavior: contain;
}

.cal[open] {
  display: flex;
  align-items: center;
  justify-content: center;
}

.cal::backdrop {
  background-color: var(--gf-color-scrim);
}

.cal__panel {
  width: 360px;
  max-width: calc(100vw - 32px);
  padding: var(--gf-space-lg);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-modal);
}

.cal__head {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  margin-bottom: var(--gf-space-md);
}

.cal__title {
  flex: 1 1 auto;
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-semibold);
  font-variant-numeric: tabular-nums;
}

.cal__prev {
  transform: rotate(180deg);
}

.cal__close {
  margin-left: auto;
}

.cal__week,
.cal__grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: 2px;
}

.cal__week {
  margin-bottom: var(--gf-space-xs);
}

.cal__week span {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 28px;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
}

.cal__day {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 36px;
  border: 0;
  border-radius: var(--gf-radius-sm);
  background-color: transparent;
  color: var(--gf-color-ink);
  font-size: var(--gf-text-body);
  font-variant-numeric: tabular-nums;
  transition: background-color var(--gf-duration-fast) var(--gf-ease-out);
}

.cal__day:hover:not(:disabled) {
  background-color: var(--gf-color-surface-soft);
}

.cal__day.is-out {
  color: var(--gf-color-ink-muted);
}

.cal__day.is-range {
  border-radius: 0;
  background-color: var(--gf-color-primary-subtle);
}

.cal__day.is-selected {
  background-color: var(--gf-color-primary-button);
  color: var(--gf-color-ink-inverse);
  font-weight: var(--gf-weight-semibold);
}

.cal__day.is-today:not(.is-selected) {
  box-shadow: inset 0 0 0 1px var(--gf-color-primary);
}

.cal__day:disabled {
  color: var(--gf-color-ink-muted);
  opacity: 0.45;
  text-decoration: line-through;
}

.cal__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  margin-top: var(--gf-space-md);
  padding-top: var(--gf-space-md);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.cal__summary {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  font-variant-numeric: tabular-nums;
}

.cal__actions {
  display: flex;
  gap: var(--gf-space-sm);
}
</style>
