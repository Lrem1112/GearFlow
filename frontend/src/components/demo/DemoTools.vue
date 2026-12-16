<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import { useDemoSession } from '@/composables/useDemoSession'
import { useAuthStore } from '@/stores/auth'
import { useDataStore } from '@/stores/data'
import { AI_DEMO_STATES, UI_MODES, useUiStore } from '@/stores/ui'
import type { AiDemoState, UiMode } from '@/stores/ui'
import { DEMO_TIMEZONE, DEMO_TODAY } from '@/types/entities'
import { SYSTEM_ROLE_LABELS } from '@/types/labels'

/** Hover timing: a short delay in, a longer grace period out. */
const HOVER_OPEN_MS = 220
const HOVER_CLOSE_MS = 400
const NOTE_MS = 2600

const ui = useUiStore()
const auth = useAuthStore()
const business = useDataStore()
const route = useRoute()
const router = useRouter()
const { resetDemo } = useDemoSession()

const rootRef = ref<HTMLElement | null>(null)
const tabRef = ref<HTMLButtonElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)

const open = ref(false)
const pinned = ref(false)
const confirmingReset = ref(false)
const resetting = ref(false)
const note = ref('')
const loginAccount = ref('')

let openTimer: ReturnType<typeof setTimeout> | null = null
let closeTimer: ReturnType<typeof setTimeout> | null = null
let noteTimer: ReturnType<typeof setTimeout> | null = null

const isLogin = computed(() => route.name === 'login')

const accountValue = computed(() =>
  isLogin.value ? loginAccount.value : (auth.currentUser?.user_id ?? ''),
)

const identityName = computed(() => auth.currentUser?.display_name ?? '未登录')

const identityLine = computed(() => {
  if (isLogin.value) return '登录页 · 未建立会话'
  if (!auth.currentUser) return '未选择账号'
  return auth.role ? SYSTEM_ROLE_LABELS[auth.role] : '未选择账号'
})

const modeHint = computed(() => UI_MODES.find((item) => item.value === ui.mode)?.hint ?? '')
const aiHint = computed(
  () => AI_DEMO_STATES.find((item) => item.value === ui.aiDemoState)?.hint ?? '',
)

const followHint = computed(() => {
  if (ui.realTodayForced) return '真实后端模式固定跟随本机真实日期，不可切换。'
  return ui.followRealToday
    ? '按本机日期显示，业务数据不变。'
    : '固定 ' + DEMO_TODAY + '，打开后按本机日期。'
})

const seedCounts = computed(() => [
  { label: '账号', value: auth.accounts.length },
  { label: '项目', value: business.projects.length },
  { label: '设备', value: business.equipmentInstances.length },
  { label: '申请', value: business.borrowRequests.length },
])

const showDot = computed(() => ui.hasDevOverride || ui.followRealToday)

function hoverCapable(): boolean {
  return window.matchMedia('(hover: hover) and (pointer: fine)').matches
}

function clearOpenTimer(): void {
  if (openTimer !== null) {
    clearTimeout(openTimer)
    openTimer = null
  }
}

function clearCloseTimer(): void {
  if (closeTimer !== null) {
    clearTimeout(closeTimer)
    closeTimer = null
  }
}

function clearTimers(): void {
  clearOpenTimer()
  clearCloseTimer()
}

/**
 * Only focus *inside the panel* holds it open. Focus parked on the tab itself
 * must not pin it, otherwise a hover-opened panel could never collapse again
 * after Esc returned focus to the tab.
 */
function focusInside(): boolean {
  const panel = panelRef.value
  return panel !== null && panel.contains(document.activeElement)
}

/** Hover opens after 220ms; touch and pen never wait on it. */
function scheduleOpen(): void {
  if (!hoverCapable()) return
  clearCloseTimer()
  if (open.value || openTimer !== null) return
  openTimer = setTimeout(() => {
    openTimer = null
    open.value = true
  }, HOVER_OPEN_MS)
}

/** Leaving starts a 400ms grace period so the pointer can cross into the panel. */
function scheduleClose(): void {
  if (!hoverCapable()) return
  clearOpenTimer()
  if (pinned.value || focusInside()) return
  if (closeTimer !== null) return
  closeTimer = setTimeout(() => {
    closeTimer = null
    if (!pinned.value && !focusInside()) open.value = false
  }, HOVER_CLOSE_MS)
}

function onPanelEnter(): void {
  clearCloseTimer()
}

function onPanelFocusIn(): void {
  clearCloseTimer()
}

function closeAll(focusTab = false): void {
  clearTimers()
  open.value = false
  pinned.value = false
  confirmingReset.value = false
  if (focusTab) tabRef.value?.focus()
}

/** Click and tap toggle a pinned panel; keyboard reaches it through the tab. */
function onTabClick(): void {
  clearTimers()
  if (open.value) {
    closeAll()
    return
  }
  open.value = true
  pinned.value = true
}

function flash(message: string): void {
  note.value = message
  if (noteTimer !== null) clearTimeout(noteTimer)
  noteTimer = setTimeout(() => {
    noteTimer = null
    note.value = ''
  }, NOTE_MS)
}

function onAccountChange(event: Event): void {
  const select = event.target as HTMLSelectElement
  const nextId = select.value
  if (isLogin.value) {
    loginAccount.value = nextId
    // The login screen owns the session: only tell it which account to fill.
    window.dispatchEvent(
      new CustomEvent('gf:demo-login-account', { detail: { accountId: nextId } }),
    )
    flash('已通知登录页填入该账号，仍需点「登录」。')
    select.value = nextId
    return
  }
  if (!auth.switchAccount(nextId)) {
    select.value = auth.currentUser?.user_id ?? ''
    flash('该账号已停用，不能切换。')
    return
  }
  const roles = route.meta.roles
  if (roles && auth.role && !roles.includes(auth.role)) {
    void router.replace(auth.defaultRoute)
  }
  flash('已切换为 ' + identityName.value)
}

function pickMode(value: UiMode): void {
  ui.setMode(value)
  flash('页面状态：' + (UI_MODES.find((item) => item.value === value)?.label ?? value))
}

function pickAiState(value: AiDemoState): void {
  ui.setAiDemoState(value)
  flash('AI 建议：' + (AI_DEMO_STATES.find((item) => item.value === value)?.label ?? value))
}

function onFollowToday(event: Event): void {
  const input = event.target as HTMLInputElement
  ui.setFollowRealToday(input.checked)
}

function onResetConfirm(): void {
  if (resetting.value) return
  resetting.value = true
  confirmingReset.value = false
  note.value = '已恢复初始演示数据，正在刷新…'
  resetDemo()
}

function hideTools(): void {
  closeAll()
  ui.setDemoToolsHidden(true)
}

function showTools(): void {
  ui.setDemoToolsHidden(false)
  void nextTick(() => tabRef.value?.focus())
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape' && open.value) {
    // A native dialog owns Escape while it is open.
    if (document.querySelector('dialog[open]') !== null) return
    event.preventDefault()
    closeAll(true)
    return
  }
  if (event.altKey && event.shiftKey && event.code === 'KeyD') {
    event.preventDefault()
    if (ui.demoToolsHidden) showTools()
    else hideTools()
  }
}

/** A pinned panel closes when the page is clicked anywhere outside it. */
function onDocumentPointerDown(event: PointerEvent): void {
  if (!open.value || !pinned.value) return
  const root = rootRef.value
  if (root !== null && event.target instanceof Node && root.contains(event.target)) return
  closeAll()
}

watch(
  () => route.query.demo,
  (value) => {
    if (value === '1' && ui.demoToolsHidden) ui.setDemoToolsHidden(false)
  },
  { immediate: true },
)

watch(
  () => route.fullPath,
  () => {
    closeAll()
  },
)

watch(
  () => auth.accounts,
  (accounts) => {
    if (loginAccount.value && accounts.some((item) => item.user_id === loginAccount.value)) return
    const preferred =
      accounts.find((item) => item.enabled && item.user_id === 'u-manager-li') ??
      accounts.find((item) => item.enabled)
    loginAccount.value = preferred?.user_id ?? ''
  },
  { immediate: true },
)

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  document.addEventListener('pointerdown', onDocumentPointerDown)
})

onBeforeUnmount(() => {
  clearTimers()
  if (noteTimer !== null) clearTimeout(noteTimer)
  window.removeEventListener('keydown', onKeydown)
  document.removeEventListener('pointerdown', onDocumentPointerDown)
})
</script>

<template>
  <button
    v-if="ui.demoToolsHidden"
    type="button"
    class="demo-restore"
    @click="showTools"
  >
    <AppIcon name="shield" :size="16" />
    <span>显示演示工具</span>
  </button>

  <aside v-else ref="rootRef" class="demo" :class="{ 'is-open': open }" aria-label="演示工具">
    <button
      ref="tabRef"
      type="button"
      class="demo__tab"
      aria-label="演示工具"
      aria-controls="demo-tools-panel"
      :aria-expanded="open"
      @click="onTabClick"
      @pointerenter="scheduleOpen"
      @pointerleave="scheduleClose"
    >
      <span v-if="showDot" class="demo__dot" aria-hidden="true" />
      <AppIcon name="shield" :size="16" />
      <span class="demo__tab-text">演示</span>
    </button>

    <Transition name="demo-panel">
      <div
        v-if="open"
        id="demo-tools-panel"
        ref="panelRef"
        class="demo__panel"
        @pointerenter="onPanelEnter"
        @pointerleave="scheduleClose"
        @focusin="onPanelFocusIn"
      >
        <header class="demo__head">
          <div>
            <p class="demo__title">演示工具</p>
            <p class="demo__sub">只影响本机演示，不改业务数据</p>
          </div>
          <button
            type="button"
            class="gf-icon-btn"
            aria-label="收起演示工具"
            @click="closeAll(true)"
          >
            <AppIcon name="chevron-right" :size="16" />
          </button>
        </header>

        <div class="demo__body">
          <section class="demo__group">
            <div class="demo__identity">
              <span class="demo__avatar" aria-hidden="true">{{ auth.initials }}</span>
              <div class="demo__identity-text">
                <p class="demo__name">{{ identityName }}</p>
                <p class="demo__role">{{ identityLine }}</p>
              </div>
            </div>

            <label class="demo__field">
              <span class="demo__label">{{ isLogin ? '选择要填入的账号' : '切换账号' }}</span>
              <select
                class="gf-select demo__select"
                data-testid="demo-account-switcher"
                :value="accountValue"
                @change="onAccountChange"
              >
                <option
                  v-for="account in auth.accounts"
                  :key="account.user_id"
                  :value="account.user_id"
                  :disabled="!account.enabled"
                >
                  {{ account.display_name }} · {{ SYSTEM_ROLE_LABELS[account.system_role] }}{{ account.enabled ? '' : '（停用）' }}
                </option>
              </select>
            </label>
            <p v-if="isLogin" class="demo__hint">
              登录页不直接建立会话：选择后由登录页填入账号，仍需点「登录」。
            </p>
          </section>

          <section class="demo__group">
            <p class="demo__label">页面状态</p>
            <div class="demo__chips demo__chips--5" role="group" aria-label="页面状态">
              <button
                v-for="item in UI_MODES"
                :key="item.value"
                type="button"
                class="demo__chip"
                :class="{ 'is-active': ui.mode === item.value }"
                :aria-pressed="ui.mode === item.value"
                :data-testid="'demo-mode-' + item.value"
                @click="pickMode(item.value)"
              >
                {{ item.label }}
              </button>
            </div>
            <p class="demo__hint">{{ modeHint }}</p>
          </section>

          <section class="demo__group">
            <p class="demo__label">AI 建议 · 立项填报</p>
            <div class="demo__chips demo__chips--6" role="group" aria-label="AI 建议状态">
              <button
                v-for="item in AI_DEMO_STATES"
                :key="item.value"
                type="button"
                class="demo__chip"
                :class="{ 'is-active': ui.aiDemoState === item.value }"
                :aria-pressed="ui.aiDemoState === item.value"
                :data-testid="'demo-ai-' + item.value"
                @click="pickAiState(item.value)"
              >
                {{ item.label }}
              </button>
            </div>
            <p class="demo__hint">{{ aiHint }}</p>
          </section>

          <section class="demo__group">
            <div class="demo__date">
              <p class="demo__label">演示日期</p>
              <p class="demo__date-value">
                <span class="gf-mono">{{ ui.today }}</span>
                <span class="demo__date-zone">{{ DEMO_TIMEZONE }}</span>
              </p>
            </div>
            <label class="demo__switch" :class="{ 'is-disabled': ui.realTodayForced }">
              <input
                type="checkbox"
                :checked="ui.followRealToday"
                :disabled="ui.realTodayForced"
                @change="onFollowToday"
              />
              <span>跟随真实今天</span>
            </label>
            <p class="demo__hint">{{ followHint }}</p>
          </section>

          <section class="demo__group">
            <template v-if="!confirmingReset">
              <button
                type="button"
                class="gf-btn gf-btn--sm demo__action"
                @click="confirmingReset = true"
              >
                <AppIcon name="reset" :size="14" />
                重置演示数据
              </button>
            </template>
            <template v-else>
              <p class="demo__label">确认重置？</p>
              <p class="demo__hint">丢弃本机改动，回到初始演示数据并刷新页面。</p>
              <div class="demo__confirm">
                <button
                  type="button"
                  class="gf-btn gf-btn--sm gf-btn--danger demo__action"
                  :disabled="resetting"
                  @click="onResetConfirm"
                >
                  {{ resetting ? '正在重置…' : '确认重置' }}
                </button>
                <button
                  type="button"
                  class="gf-btn gf-btn--sm gf-btn--quiet demo__action"
                  :disabled="resetting"
                  @click="confirmingReset = false"
                >
                  取消
                </button>
              </div>
            </template>
          </section>

          <details class="demo__details">
            <summary class="demo__summary">
              <span>演示数据说明</span>
              <AppIcon name="chevron-down" :size="14" class="demo__summary-icon" />
            </summary>
            <ul class="demo__facts">
              <li v-for="item in seedCounts" :key="item.label">
                <strong class="gf-num">{{ item.value }}</strong>{{ item.label }}
              </li>
            </ul>
            <p class="demo__hint">
              固定演示日 {{ DEMO_TODAY }}（{{ DEMO_TIMEZONE }}）。演示中的写操作只在本次会话内生效，刷新或重置即回到初始演示数据。
            </p>
          </details>
        </div>

        <footer class="demo__foot">
          <p v-if="note" class="demo__note" role="status">{{ note }}</p>
          <p v-else class="demo__foot-hint">Alt+Shift+D 隐藏或恢复</p>
          <button
            type="button"
            class="gf-btn gf-btn--sm gf-btn--quiet demo__action"
            @click="hideTools"
          >
            隐藏
          </button>
        </footer>
      </div>
    </Transition>
  </aside>
</template>

<style scoped>
/* Right-edge dock: the tab keeps a 34px footprint until the panel slides out,
   so a collapsed demo never covers a business control. */
.demo {
  position: fixed;
  top: 50%;
  right: 0;
  z-index: var(--gf-z-devpanel);
  display: flex;
  align-items: center;
  transform: translateY(-50%);
  pointer-events: none;
}

.demo__tab {
  order: 2;
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--gf-space-sm);
  width: 34px;
  padding: 14px 0;
  border: var(--gf-border-width) solid var(--gf-color-hairline-dark);
  border-right: 0;
  border-radius: var(--gf-radius-sm) 0 0 var(--gf-radius-sm);
  background-color: var(--gf-color-surface-dark);
  color: var(--gf-color-ink-inverse);
  pointer-events: auto;
  transition:
    background-color var(--gf-duration-fast) var(--gf-ease-out),
    color var(--gf-duration-fast) var(--gf-ease-out);
}

.demo__tab:hover {
  background-color: var(--gf-color-surface-dark-card);
}

.demo__tab:focus-visible {
  outline: var(--gf-focus-width) solid var(--gf-color-focus-dark);
  outline-offset: -3px;
}

.demo.is-open .demo__tab {
  border-top-left-radius: 0;
  border-bottom-left-radius: 0;
}

.demo__tab-text {
  writing-mode: vertical-rl;
  text-orientation: upright;
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-medium);
  line-height: 1;
  letter-spacing: 0.16em;
}

.demo__dot {
  position: absolute;
  top: 5px;
  right: 5px;
  width: var(--gf-dot-size);
  height: var(--gf-dot-size);
  border-radius: var(--gf-radius-pill);
  background-color: var(--gf-color-primary);
}

.demo__panel {
  order: 1;
  display: flex;
  flex-direction: column;
  width: 296px;
  max-height: min(76dvh, 620px);
  overflow: hidden;
  border: var(--gf-border-width) solid var(--gf-color-hairline-strong);
  border-right: 0;
  border-radius: var(--gf-radius-md) 0 0 var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-modal);
  pointer-events: auto;
}

/* One authored entrance: the panel slides out of the edge it belongs to. */
.demo-panel-enter-active {
  transition:
    transform var(--gf-duration-base) var(--gf-ease-out),
    opacity var(--gf-duration-base) var(--gf-ease-out);
}

.demo-panel-leave-active {
  transition:
    transform var(--gf-duration-fast) var(--gf-ease-in-out),
    opacity var(--gf-duration-fast) var(--gf-ease-in-out);
}

.demo-panel-enter-from,
.demo-panel-leave-to {
  transform: translateX(12px);
  opacity: 0;
}

.demo__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md) var(--gf-space-md) var(--gf-space-md) var(--gf-space-lg);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
  background-color: var(--gf-color-surface-soft);
}

.demo__title {
  font-size: var(--gf-text-title);
  line-height: var(--gf-leading-title);
  letter-spacing: var(--gf-tracking-title);
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink);
}

.demo__sub {
  margin-top: 2px;
  font-size: var(--gf-text-badge);
  line-height: 1.4;
  color: var(--gf-color-ink-secondary);
}

.demo__body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 0 var(--gf-space-lg) var(--gf-space-sm);
}

.demo__group {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) 0;
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.demo__group:first-child {
  border-top: 0;
}

.demo__identity {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
}

.demo__avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-semibold);
}

.demo__identity-text {
  min-width: 0;
}

.demo__name {
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-semibold);
  line-height: 1.3;
  color: var(--gf-color-ink);
}

.demo__role {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.demo__field {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
}

.demo__label {
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  color: var(--gf-color-ink-secondary);
}

.demo__select {
  font-size: var(--gf-text-micro);
}

.demo__chips {
  display: grid;
  gap: 2px;
  padding: 2px;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.demo__chips--5 {
  grid-template-columns: repeat(5, minmax(0, 1fr));
}

.demo__chips--6 {
  grid-template-columns: repeat(6, minmax(0, 1fr));
}

.demo__chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 26px;
  padding: 0 2px;
  border: 0;
  border-radius: var(--gf-radius-xs);
  background-color: transparent;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-medium);
  line-height: 1;
  white-space: nowrap;
  transition:
    background-color var(--gf-duration-fast) var(--gf-ease-out),
    color var(--gf-duration-fast) var(--gf-ease-out);
}

.demo__chip:hover {
  background-color: var(--gf-color-surface);
  color: var(--gf-color-ink);
}

.demo__chip.is-active {
  background-color: var(--gf-color-surface);
  color: var(--gf-color-ink);
  font-weight: var(--gf-weight-semibold);
  box-shadow: var(--gf-shadow-card);
}

.demo__chip:focus-visible {
  outline: var(--gf-focus-width) solid var(--gf-color-focus);
  outline-offset: -2px;
}

.demo__hint {
  font-size: var(--gf-text-micro);
  line-height: 1.45;
  color: var(--gf-color-ink-secondary);
}

.demo__date {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.demo__date-value {
  display: flex;
  align-items: baseline;
  gap: var(--gf-space-sm);
  color: var(--gf-color-ink);
}

.demo__date-zone {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.demo__switch {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
}

.demo__switch input {
  width: 14px;
  height: 14px;
  accent-color: var(--gf-color-primary);
}

.demo__switch.is-disabled {
  color: var(--gf-color-ink-secondary);
  cursor: not-allowed;
}

.demo__switch input:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.demo__confirm {
  display: flex;
  gap: var(--gf-space-sm);
}

.demo__details {
  padding: var(--gf-space-sm) 0;
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.demo__summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  list-style: none;
  cursor: pointer;
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  color: var(--gf-color-ink-secondary);
}

.demo__summary::-webkit-details-marker {
  display: none;
}

.demo__summary:hover {
  color: var(--gf-color-ink);
}

.demo__summary:focus-visible {
  outline: var(--gf-focus-width) solid var(--gf-color-focus);
  outline-offset: 2px;
}

.demo__summary-icon {
  transition: transform var(--gf-duration-fast) var(--gf-ease-out);
}

.demo__details[open] .demo__summary-icon {
  transform: rotate(180deg);
}

.demo__facts {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gf-space-xs) var(--gf-space-md);
  margin: var(--gf-space-sm) 0;
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.demo__facts strong {
  margin-right: 2px;
  color: var(--gf-color-ink);
  font-weight: var(--gf-weight-semibold);
}

.demo__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md) var(--gf-space-sm) var(--gf-space-lg);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  background-color: var(--gf-color-surface-soft);
}

.demo__foot-hint {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.demo__note {
  margin-right: auto;
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink);
}

/* Hidden state: no visual trace, but the restore control stays in tab order. */
.demo-restore {
  position: fixed;
  top: 50%;
  right: 0;
  z-index: var(--gf-z-devpanel);
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  padding: 10px 14px;
  border: var(--gf-border-width) solid var(--gf-color-hairline-dark);
  border-right: 0;
  border-radius: var(--gf-radius-sm) 0 0 var(--gf-radius-sm);
  background-color: var(--gf-color-surface-dark);
  color: var(--gf-color-ink-inverse);
  font-size: var(--gf-text-micro);
  white-space: nowrap;
  transform: translateY(-50%);
  opacity: 0;
  pointer-events: none;
}

.demo-restore:focus-visible {
  opacity: 1;
  pointer-events: auto;
  outline: var(--gf-focus-width) solid var(--gf-color-focus-dark);
  outline-offset: -3px;
}

@media (pointer: coarse) {
  /* Touch controls are 44px tall, so the panel needs a little more room before
     its body starts scrolling on a 390×844 phone. */
  .demo__panel {
    max-height: min(86dvh, 720px);
  }

  .demo__tab {
    width: 44px;
    padding: 18px 0;
  }

  .demo__chip {
    height: var(--gf-control-height-touch);
    font-size: var(--gf-text-micro);
  }

  .demo__select,
  .demo__action {
    min-height: var(--gf-control-height-touch);
  }

  .demo__switch {
    min-height: var(--gf-control-height-touch);
  }

  .demo__switch input {
    width: 20px;
    height: 20px;
  }

  /* No physical keyboard on touch: keep the footer for the hide action only. */
  .demo__foot {
    justify-content: flex-end;
  }

  .demo__foot-hint {
    display: none;
  }
}

/* Narrow viewports (mouse or touch) get the same 44px edge tab: below 768px the
   pointer may be a finger, and the tab is the only way in. Desktop stays 34px. */
@media (max-width: 768px) {
  .demo__tab {
    width: 44px;
    padding: 18px 0;
  }
}

@media (max-width: 560px) {
  .demo__panel {
    width: min(296px, calc(100vw - 44px));
  }
}

@media (prefers-reduced-motion: reduce) {
  .demo__tab,
  .demo__chip,
  .demo__summary-icon {
    transition: none;
  }

  .demo-panel-enter-active,
  .demo-panel-leave-active {
    transition: opacity var(--gf-duration-fast) linear;
  }

  .demo-panel-enter-from,
  .demo-panel-leave-to {
    transform: none;
  }
}
</style>
