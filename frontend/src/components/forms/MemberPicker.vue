<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'

import AppIcon from '../AppIcon.vue'
import type { User } from '@/types/entities'

/**
 * Optional project members. The lead is shown separately and never appears in
 * the candidate list; participants are stored as project_members rows.
 */
const props = withDefaults(
  defineProps<{
    modelValue: string[]
    options: User[]
    excludeId?: string | null
    disabled?: boolean
  }>(),
  { excludeId: null, disabled: false },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: string[]): void
}>()

const open = ref(false)
const draft = ref<string[]>([])
const query = ref('')
const dialogRef = ref<HTMLDialogElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)
let pointerDownOutside = false

const candidates = computed(() =>
  props.options.filter((user) => user.enabled && user.user_id !== props.excludeId),
)

const filtered = computed(() => {
  const keyword = query.value.trim().toLowerCase()
  if (!keyword) return candidates.value
  return candidates.value.filter((user) =>
    (user.display_name + ' ' + user.account).toLowerCase().includes(keyword),
  )
})

const selected = computed(() =>
  props.modelValue
    .map((id) => props.options.find((user) => user.user_id === id))
    .filter((user): user is User => Boolean(user)),
)

function startPick(): void {
  draft.value = [...props.modelValue]
  query.value = ''
  open.value = true
}

function toggle(id: string): void {
  draft.value = draft.value.includes(id)
    ? draft.value.filter((item) => item !== id)
    : [...draft.value, id]
}

function confirm(): void {
  emit('update:modelValue', draft.value)
  open.value = false
}

function remove(id: string): void {
  emit(
    'update:modelValue',
    props.modelValue.filter((item) => item !== id),
  )
}

function lockMain(locked: boolean): void {
  const main = document.getElementById('main')
  if (!main) return
  main.classList.toggle('is-locked', locked)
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
  if (shouldClose) open.value = false
}

function onNativeClose(): void {
  lockMain(false)
  if (open.value) open.value = false
}

watch(open, (value) => {
  const dialog = dialogRef.value
  if (!dialog) return
  if (value && !dialog.open) {
    dialog.showModal()
    lockMain(true)
    void nextTick(() => dialog.querySelector<HTMLElement>('input')?.focus())
  } else if (!value && dialog.open) {
    dialog.close()
  }
})
</script>

<template>
  <div class="members">
    <ul v-if="selected.length" class="members__chips">
      <li v-for="user in selected" :key="user.user_id" class="members__chip">
        <span>{{ user.display_name }}</span>
        <button
          v-if="!disabled"
          type="button"
          class="members__remove"
          :aria-label="'移除 ' + user.display_name"
          @click="remove(user.user_id)"
        >
          <AppIcon name="close" :size="12" />
        </button>
      </li>
    </ul>
    <button
      type="button"
      class="gf-btn gf-btn--sm members__add"
      :disabled="disabled"
      @click="startPick"
    >
      <AppIcon name="plus" :size="14" />
      {{ selected.length ? '修改成员' : '添加成员' }}
    </button>

    <dialog
      ref="dialogRef"
      class="members__dialog"
      aria-label="选择小组成员"
      @pointerdown="onPointerDown"
      @pointerup="onPointerUp"
      @close="onNativeClose"
    >
      <section ref="panelRef" class="members__panel">
        <header class="members__head">
          <h2 class="members__title">选择小组成员</h2>
          <button type="button" class="gf-icon-btn" aria-label="关闭" @click="open = false">
            <AppIcon name="close" :size="18" />
          </button>
        </header>

        <label class="members__search">
          <AppIcon name="search" :size="14" />
          <input v-model="query" type="search" placeholder="搜索姓名或账号" />
        </label>

        <ul v-if="filtered.length" class="members__list">
          <li v-for="user in filtered" :key="user.user_id">
            <label class="members__option">
              <input
                type="checkbox"
                :checked="draft.includes(user.user_id)"
                @change="toggle(user.user_id)"
              />
              <span class="members__name">{{ user.display_name }}</span>
              <span class="members__account gf-mono">{{ user.account }}</span>
            </label>
          </li>
        </ul>
        <p v-else class="members__empty">没有匹配的成员。</p>

        <footer class="members__foot">
          <span class="members__count gf-num">已选 {{ draft.length }} 人</span>
          <span class="members__actions">
            <button type="button" class="gf-btn gf-btn--sm" @click="open = false">取消</button>
            <button type="button" class="gf-btn gf-btn--sm gf-btn--primary" @click="confirm">
              确定
            </button>
          </span>
        </footer>
      </section>
    </dialog>
  </div>
</template>

<style scoped>
.members {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
}

.members__chips {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gf-space-xs);
}

.members__chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 28px;
  padding: 0 6px 0 10px;
  border: var(--gf-border-width) solid var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-surface);
  font-size: var(--gf-text-micro);
}

.members__remove {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border: 0;
  border-radius: var(--gf-radius-pill);
  background-color: transparent;
  color: var(--gf-color-ink-secondary);
}

.members__remove:hover {
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink);
}

.members__dialog {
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
}

.members__dialog[open] {
  display: flex;
  align-items: center;
  justify-content: center;
}

.members__dialog::backdrop {
  background-color: var(--gf-color-scrim);
}

.members__panel {
  display: flex;
  flex-direction: column;
  width: 420px;
  max-width: calc(100vw - 32px);
  max-height: min(560px, calc(100dvh - 64px));
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-modal);
}

.members__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg) var(--gf-space-lg) var(--gf-space-sm);
}

.members__title {
  font-size: var(--gf-text-title);
}

.members__search {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  margin: 0 var(--gf-space-lg) var(--gf-space-sm);
  padding: 0 var(--gf-space-sm);
  min-height: var(--gf-control-height);
  border: var(--gf-border-width) solid var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-sm);
  color: var(--gf-color-ink-secondary);
}

.members__search input {
  flex: 1 1 auto;
  min-width: 0;
  border: 0;
  outline: 0;
  background: transparent;
  font-size: var(--gf-text-body);
}

.members__list {
  flex: 1 1 auto;
  min-height: 0;
  overflow: auto;
  padding: 0 var(--gf-space-lg);
}

.members__option {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  min-height: 40px;
  padding: 0 var(--gf-space-sm);
  border-radius: var(--gf-radius-sm);
  cursor: pointer;
}

.members__option:hover {
  background-color: var(--gf-color-surface-soft);
}

.members__name {
  flex: 1 1 auto;
  font-size: var(--gf-text-body);
}

.members__account {
  color: var(--gf-color-ink-secondary);
}

.members__empty {
  padding: var(--gf-space-lg);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.members__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  padding: var(--gf-space-md) var(--gf-space-lg);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.members__count {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.members__actions {
  display: flex;
  gap: var(--gf-space-sm);
}
</style>
