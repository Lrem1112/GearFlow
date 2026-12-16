<script setup lang="ts">
/**
 * 库管操作页（项目审批 / 归还验收 / 交接台）顶部的「待处理项目」切换条。
 *
 * 页面自身仍由 ?project= 决定当前项目；这里汇总当前账号可见、且在该页面仍有
 * 待处理明细的项目，选中即跳转到同一页面的对应项目，避免侧边栏固定指向首个项目
 * 后找不到已批准 / 待验收 / 待出库的其他项目。
 */
import { computed, onMounted, ref, useId, watch } from 'vue'
import { useRouter } from 'vue-router'

import { isApiError, listBatches, listProjects } from '@/api'
import { useAuthStore } from '@/stores/auth'
import type { Batch, Project } from '@/types/entities'

type TaskKind = 'review' | 'inspect' | 'handover'

interface TaskRow {
  projectId: string
  code: string
  name: string
  detail: string
}

const props = withDefaults(
  defineProps<{
    kind: TaskKind
    currentId: string
    /** 当前项目不在待处理列表时的兜底显示文案（如「PRJ-0001 毕业季宣传片」）。 */
    currentLabel?: string
    /** 页面数据刷新信号（对象引用变化时重新汇总待处理列表）。 */
    refreshKey?: object | null
  }>(),
  { currentLabel: '', refreshKey: null },
)

const ROUTES: Record<TaskKind, string> = {
  review: '/admin/review',
  inspect: '/admin/inspect',
  handover: '/admin/handover',
}
const NOUN: Record<TaskKind, string> = {
  review: '待审批项目',
  inspect: '待验收 / 待签收 / 待归档项目',
  handover: '待出库 / 已出库项目',
}

const auth = useAuthStore()
const router = useRouter()
const selectId = useId()

const tasks = ref<TaskRow[]>([])
let loadSeq = 0

function summarize(
  kind: TaskKind,
  project: Project,
  batches: Batch[],
): { detail: string } | null {
  const lines = batches.flatMap((batch) => batch.lines)
  if (kind === 'review') {
    const pending = batches.filter((batch) => batch.request.request_status === 'pending_approval')
    if (pending.length === 0) return null
    return { detail: `待审批 ${pending.length} 批` }
  }
  if (kind === 'inspect') {
    const declaring = lines.filter((line) => line.line_status === 'checked_out').length
    const awaiting = lines.filter((line) => line.line_status === 'awaiting_inspection').length
    // 负责人已标记拍摄完毕的项目明细全部终结，仍需库管在归还验收页完成归档。
    const awaitingArchive = project.project_status === 'completed'
    if (declaring + awaiting === 0) {
      return awaitingArchive ? { detail: '待归档' } : null
    }
    const parts: string[] = []
    if (declaring > 0) parts.push(`待签收 ${declaring} 件`)
    if (awaiting > 0) parts.push(`待验收 ${awaiting} 件`)
    if (awaitingArchive) parts.push('待归档')
    return { detail: parts.join(' · ') }
  }
  const ready = lines.filter((line) => line.line_status === 'ready_for_checkout').length
  const out = lines.filter((line) => line.line_status === 'checked_out').length
  if (ready + out === 0) return null
  const parts: string[] = []
  if (ready > 0) parts.push(`待出库 ${ready} 件`)
  if (out > 0) parts.push(`已出库 ${out} 件`)
  return { detail: parts.join(' · ') }
}

async function loadTasks(): Promise<void> {
  if (!auth.isManager) return
  const seq = ++loadSeq
  try {
    const projects = await listProjects({ role: 'all', include_archived: false })
    const rows = await Promise.all(
      projects.map(async (project: Project): Promise<TaskRow | null> => {
        try {
          const batches = await listBatches(project.project_id)
          const summary = summarize(props.kind, project, batches)
          if (!summary) return null
          return {
            projectId: project.project_id,
            code: project.project_code,
            name: project.name,
            detail: summary.detail,
          }
        } catch (reason) {
          // 非成员且无在办业务的项目对库管返回 403：跳过即可
          if (isApiError(reason) && reason.code === 'FORBIDDEN') return null
          throw reason
        }
      }),
    )
    if (seq !== loadSeq) return
    tasks.value = rows
      .filter((row): row is TaskRow => row !== null)
      .sort((a, b) => a.projectId.localeCompare(b.projectId))
  } catch {
    if (seq === loadSeq) tasks.value = []
  }
}

onMounted(() => {
  void loadTasks()
})
// 汇总覆盖全部项目，与 currentId 无关：不把 currentId 放进依赖，切换项目时不再重复加载。
watch(
  () => [props.kind, props.refreshKey] as const,
  ([, nextKey], [, prevKey]) => {
    // 首屏页面数据从无到有不算业务变更，挂载时已加载过一轮。
    if (prevKey == null && nextKey != null) return
    void loadTasks()
  },
)

const options = computed(() => {
  const list = tasks.value.map((task) => ({
    value: task.projectId,
    label: `${task.code} ${task.name}（${task.detail}）`,
  }))
  if (props.currentId && !list.some((item) => item.value === props.currentId)) {
    const fallback = props.currentLabel || '当前项目'
    list.unshift({ value: props.currentId, label: `${fallback}（当前项目）` })
  }
  return list
})

function onChange(event: Event): void {
  const value = (event.target as HTMLSelectElement).value
  if (!value || value === props.currentId) return
  void router.push({ path: ROUTES[props.kind], query: { project: value } })
}
</script>

<template>
  <div v-if="auth.isManager" class="task-switch" data-testid="task-project-switch">
    <label class="task-switch__label" :for="selectId">待处理项目</label>
    <select
      :id="selectId"
      class="gf-select task-switch__select"
      :value="currentId"
      :disabled="options.length === 0"
      :aria-label="'切换' + NOUN[kind]"
      @change="onChange"
    >
      <option v-if="options.length === 0" value="" disabled>当前没有{{ NOUN[kind] }}</option>
      <option v-else-if="!currentId" value="" disabled>请选择{{ NOUN[kind] }}</option>
      <option v-for="option in options" :key="option.value" :value="option.value">
        {{ option.label }}
      </option>
    </select>
  </div>
</template>

<style scoped>
.task-switch {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  width: 100%;
  box-sizing: border-box;
  margin-bottom: var(--gf-space-lg);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface-soft);
}

.task-switch__label {
  flex: none;
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink-secondary);
  white-space: nowrap;
}

.task-switch__select {
  flex: 1 1 auto;
  min-width: 0;
  width: 100%;
}
</style>
