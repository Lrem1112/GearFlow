import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { getApiMode } from '../api/config'
import { DEMO_TODAY } from '../types/entities'

/** Page-level demo states every screen renders (05 A.1). */
export type UiMode = 'normal' | 'loading' | 'empty' | 'error' | 'forbidden'

/**
 * AI suggestion states the apply panel can be forced into. "idle" is not a demo
 * state: it is what the screen shows before the first generate.
 */
export type AiDemoState = 'success' | 'loading' | 'empty' | 'error' | 'timeout' | 'quota'

export const UI_MODES: Array<{ value: UiMode; label: string; hint: string }> = [
  { value: 'normal', label: '正常', hint: '真实演示数据，请求正常返回。' },
  { value: 'loading', label: '加载', hint: '常驻等待，超 300ms 出骨架屏。' },
  { value: 'empty', label: '空', hint: '页面级空态：说明原因与下一步。' },
  { value: 'error', label: '错误', hint: '接口失败：给出原因与重试。' },
  { value: 'forbidden', label: '无权限', hint: '角色不足：说明缺哪个身份。' },
]

export const AI_DEMO_STATES: Array<{ value: AiDemoState; label: string; hint: string }> = [
  { value: 'success', label: '成功', hint: '生成 3 条草稿，采纳后才写入清单。' },
  { value: 'loading', label: '生成中', hint: '持续生成，可取消；超 20s 算超时。' },
  { value: 'empty', label: '空', hint: '未匹配台账型号，可补充场景重试。' },
  { value: 'error', label: '失败', hint: '服务不可用，不影响手动填报。' },
  { value: 'timeout', label: '超时', hint: '超 20s 停止等待，可重试或手选。' },
  { value: 'quota', label: '额度', hint: '今日额度用完，明日恢复，不阻塞。' },
]

const FOLLOW_KEY = 'gf.followRealToday'
const HIDDEN_KEY = 'gf.demoTools.hidden'

function formatToday(): string {
  // en-CA yields YYYY-MM-DD; a fixed timezone keeps the demo stable.
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date())
}

/**
 * 真实后端（real / hybrid）模式下前端的「今天」必须与后端一致，固定跟随真实日期；
 * 只有 mock 演示模式才使用固定演示日 DEMO_TODAY（可在演示工具里手动切换）。
 */
function isRealTodayForced(): boolean {
  return getApiMode() !== 'mock'
}

function readFollow(): boolean {
  if (isRealTodayForced()) return true
  try {
    return localStorage.getItem(FOLLOW_KEY) === '1'
  } catch {
    return false
  }
}

function readHidden(): boolean {
  try {
    return localStorage.getItem(HIDDEN_KEY) === '1'
  } catch {
    return false
  }
}

/**
 * Global UI switches shared by every screen: the page state, the AI suggestion
 * state, the inbox drawer, the demo clock, clean mode, and whether the demo
 * tools overlay is hidden on this machine.
 */
export const useUiStore = defineStore('ui', () => {
  const mode = ref<UiMode>('normal')
  const aiDemoState = ref<AiDemoState>('success')
  const inboxOpen = ref(false)
  const followRealToday = ref(readFollow())
  const cleanMode = ref(false)
  const demoToolsHidden = ref(readHidden())

  const today = computed(() => (followRealToday.value ? formatToday() : DEMO_TODAY))
  const isDemoToday = computed(() => today.value === DEMO_TODAY)
  const hasDevOverride = computed(() => mode.value !== 'normal' || aiDemoState.value !== 'success')
  /** 真实后端模式下「跟随真实今天」固定开启，演示工具里的开关应禁用并说明。 */
  const realTodayForced = computed(() => isRealTodayForced())

  function setMode(next: UiMode): void {
    mode.value = next
  }

  function resetMode(): void {
    mode.value = 'normal'
  }

  function setAiDemoState(next: AiDemoState): void {
    aiDemoState.value = next
  }

  function resetAiDemoState(): void {
    aiDemoState.value = 'success'
  }

  function openInbox(): void {
    inboxOpen.value = true
  }

  function closeInbox(): void {
    inboxOpen.value = false
  }

  function setFollowRealToday(value: boolean): void {
    if (realTodayForced.value && !value) return
    followRealToday.value = value
    try {
      localStorage.setItem(FOLLOW_KEY, value ? '1' : '0')
    } catch {
      /* storage unavailable: keep the in-memory value */
    }
  }

  function setCleanMode(value: boolean): void {
    cleanMode.value = value
  }

  /** Hide the demo tools with no visual trace; the choice survives a reload. */
  function setDemoToolsHidden(value: boolean): void {
    demoToolsHidden.value = value
    try {
      if (value) localStorage.setItem(HIDDEN_KEY, '1')
      else localStorage.removeItem(HIDDEN_KEY)
    } catch {
      /* storage unavailable: keep the in-memory value */
    }
  }

  function reset(): void {
    mode.value = 'normal'
    aiDemoState.value = 'success'
    inboxOpen.value = false
    followRealToday.value = realTodayForced.value
    cleanMode.value = false
    try {
      localStorage.removeItem(FOLLOW_KEY)
    } catch {
      /* ignore */
    }
  }

  return {
    mode,
    aiDemoState,
    inboxOpen,
    followRealToday,
    cleanMode,
    demoToolsHidden,
    today,
    isDemoToday,
    hasDevOverride,
    realTodayForced,
    setMode,
    resetMode,
    setAiDemoState,
    resetAiDemoState,
    openInbox,
    closeInbox,
    setFollowRealToday,
    setCleanMode,
    setDemoToolsHidden,
    reset,
  }
})