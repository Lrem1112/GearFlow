<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import Drawer from '@/components/Drawer.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import TableRegion from '@/components/static/TableRegion.vue'
import { listAccounts, listAssets, listBatches, listProjects } from '@/api'
import { useResource } from '@/composables/useResource'
import { useUiStore } from '@/stores/ui'
import type {
  AssetView,
  Batch,
  BorrowLineView,
  BorrowRequest,
  PhysicalStatus,
  Project,
  RequestStatus,
  User,
} from '@/types/entities'
import {
  LINE_STATUS_LABELS,
  LINE_STATUS_TONE,
  PHYSICAL_STATUS_LABELS,
  PHYSICAL_STATUS_TONE,
  PROJECT_STATUS_LABELS,
  PROJECT_STATUS_TONE,
  REQUEST_STATUS_LABELS,
  REQUEST_STATUS_TONE,
  REQUEST_TYPE_LABELS,
} from '@/types/labels'
import type { Tone } from '@/types/labels'
import { formatDateRangeCompact } from '@/utils/format'

interface PendingRow {
  project: Project
  batch: Batch
}

interface LineRow {
  project: Project
  request: BorrowRequest
  line: BorrowLineView
}

interface NearRow {
  project: Project
  daysToStart: number
  requestStatus: RequestStatus | null
}

interface DashboardData {
  today: string
  assets: AssetView[]
  users: User[]
  pending: PendingRow[]
  checkouts: LineRow[]
  inspections: LineRow[]
  overdue: LineRow[]
  near: NearRow[]
}

interface TodoCard {
  key: 'pending' | 'checkout' | 'inspection' | 'overdue'
  label: string
  count: number | null
  tone: Tone
  action: 'drawer' | 'link'
  to: string
}

interface StatusSlice {
  status: PhysicalStatus
  label: string
  count: number
  share: string
  dash: string
  offset: number
}

const ui = useUiStore()
const router = useRouter()

const RING_RADIUS = 54
const RING_LENGTH = 2 * Math.PI * RING_RADIUS
const CATEGORY_SEQUENCE: PhysicalStatus[] = [
  'available',
  'in_use',
  'awaiting_inspection',
  'under_repair',
  'retired',
]
const NEAR_WINDOW_DAYS = 7

function dayDiff(from: string, to: string): number {
  const start = Date.parse(from + 'T00:00:00Z')
  const end = Date.parse(to + 'T00:00:00Z')
  return Math.round((end - start) / 86400000)
}

/**
 * Counts come from the same source as the approval / inspection / handover screens.
 * Nothing is hard-coded: no rows means zero, a failed call means null (rendered as —).
 */
async function loadDashboard(): Promise<DashboardData> {
  const today = ui.today
  const [projects, assets, users] = await Promise.all([
    listProjects({ role: 'all' }),
    listAssets(),
    listAccounts(),
  ])
  const groups = await Promise.all(projects.map((project) => listBatches(project.project_id)))
  const batches = groups.flat()
  const byId = new Map<string, Project>()
  for (const project of projects) byId.set(project.project_id, project)

  const pending: PendingRow[] = []
  const checkouts: LineRow[] = []
  const inspections: LineRow[] = []
  const overdue: LineRow[] = []

  for (const batch of batches) {
    const project = byId.get(batch.request.project_id)
    if (!project) continue
    if (batch.request.request_status === 'pending_approval') {
      pending.push({ project, batch })
    }
    for (const line of batch.lines) {
      const row: LineRow = { project, request: batch.request, line }
      if (line.line_status === 'ready_for_checkout' && line.planned_start === today) {
        checkouts.push(row)
      }
      if (line.line_status === 'awaiting_inspection') inspections.push(row)
      if (line.line_status === 'checked_out' && line.planned_end < today) {
        overdue.push(row)
      }
    }
  }

  /**
   * One badge per project: a pending batch wins, otherwise the newest submitted
   * request. Batches are walked oldest-first so the last write is the newest.
   */
  const requestByProject = new Map<string, RequestStatus>()
  const chronological = [...batches].sort((a, b) =>
    (a.request.submitted_at ?? '').localeCompare(b.request.submitted_at ?? ''),
  )
  for (const batch of chronological) {
    const projectId = batch.request.project_id
    if (requestByProject.get(projectId) === 'pending_approval') continue
    requestByProject.set(projectId, batch.request.request_status)
  }

  const near = projects
    .filter((project) => project.project_status !== 'archived')
    .map((project) => ({
      project,
      daysToStart: dayDiff(today, project.planned_start),
      requestStatus: requestByProject.get(project.project_id) ?? null,
    }))
    .filter((row) => row.daysToStart >= -NEAR_WINDOW_DAYS && row.daysToStart <= NEAR_WINDOW_DAYS)
    .sort((a, b) => a.project.planned_start.localeCompare(b.project.planned_start))

  return { today, assets, users, pending, checkouts, inspections, overdue, near }
}

/**
 * A quiet day (all four counts at zero) still shows the project and device panels:
 * only the demo empty switch replaces the page with the empty state panel.
 */
const resource = useResource(loadDashboard)

const view = computed(() => resource.data.value)
const forcedEmpty = computed(() => ui.mode === 'empty')
const isForbidden = computed(() => {
  const code = resource.error.value?.code
  return code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN'
})
const isError = computed(() => resource.error.value !== null && !isForbidden.value)
const isEmpty = computed(() => forcedEmpty.value)

const awaiting = computed(() => resource.pending.value && resource.data.value === null)

const totalAssets = computed(() => view.value?.assets.length ?? 0)

const userNames = computed(() => {
  const names = new Map<string, string>()
  for (const user of view.value?.users ?? []) names.set(user.user_id, user.display_name)
  return names
})

function leadName(project: Project): string {
  return userNames.value.get(project.equipment_lead_id) ?? '—'
}

const cards = computed<TodoCard[]>(() => {
  const value = view.value
  const firstInspection = value?.inspections[0]
  const firstOverdue = value?.overdue[0]
  return [
    {
      key: 'pending',
      label: '待审批申请',
      count: value ? value.pending.length : null,
      tone: 'warning',
      action: 'drawer',
      to: '',
    },
    {
      key: 'checkout',
      label: '今日待出库',
      count: value ? value.checkouts.length : null,
      tone: 'info',
      action: 'drawer',
      to: '',
    },
    {
      key: 'inspection',
      label: '待验收',
      count: value ? value.inspections.length : null,
      tone: 'warning',
      action: 'link',
      to: firstInspection
        ? '/admin/inspect?project=' + firstInspection.project.project_id
        : '/admin/inspect',
    },
    {
      key: 'overdue',
      label: '超期未还',
      count: value ? value.overdue.length : null,
      tone: 'danger',
      action: 'link',
      to: firstOverdue
        ? '/admin/handover?project=' + firstOverdue.project.project_id
        : '/admin/handover',
    },
  ]
})

const statusSlices = computed<StatusSlice[]>(() => {
  const assets = view.value?.assets ?? []
  const total = assets.length
  let cursor = 0
  return CATEGORY_SEQUENCE.map((status) => {
    const count = assets.filter((asset) => asset.physical_status === status).length
    const share = total > 0 ? count / total : 0
    const length = share * RING_LENGTH
    const gap = count > 0 && total > 1 ? Math.min(3, length / 4) : 0
    const drawn = Math.max(length - gap, 0)
    const slice: StatusSlice = {
      status,
      label: PHYSICAL_STATUS_LABELS[status],
      count,
      share: total > 0 ? (share * 100).toFixed(1) + '%' : '—',
      dash: String(drawn) + ' ' + String(RING_LENGTH - drawn),
      offset: -cursor,
    }
    cursor += length
    return slice
  })
})

const pendingOpen = ref(false)
const checkoutOpen = ref(false)

function openDrawer(key: TodoCard['key']): void {
  if (key === 'pending') pendingOpen.value = true
  if (key === 'checkout') checkoutOpen.value = true
}

function openAssets(): void {
  void router.push('/admin/assets')
}

interface PendingGroup {
  project: Project
  rows: PendingRow[]
}

const pendingGroups = computed<PendingGroup[]>(() => {
  const groups: PendingGroup[] = []
  for (const row of view.value?.pending ?? []) {
    const existing = groups.find((group) => group.project.project_id === row.project.project_id)
    if (existing) existing.rows.push(row)
    else groups.push({ project: row.project, rows: [row] })
  }
  return groups
})

interface CheckoutGroup {
  project: Project
  rows: LineRow[]
}

const checkoutGroups = computed<CheckoutGroup[]>(() => {
  const groups: CheckoutGroup[] = []
  for (const row of view.value?.checkouts ?? []) {
    const existing = groups.find((group) => group.project.project_id === row.project.project_id)
    if (existing) existing.rows.push(row)
    else groups.push({ project: row.project, rows: [row] })
  }
  return groups
})

function stamp(iso: string | null): string {
  if (!iso) return '—'
  return iso.replace('T', ' ').slice(0, 16)
}

function startLabel(row: NearRow): string {
  if (row.daysToStart === 0) return '今日开机'
  if (row.daysToStart > 0) return String(row.daysToStart) + ' 天后开机'
  return '已开机 ' + String(Math.abs(row.daysToStart)) + ' 天'
}
</script>

<template>
  <div class="gf-page dash" :data-ready="resource.ready.value ? 'true' : 'false'" data-screen="P1">
    <header class="dash__head">
      <div class="dash__titles">
        <h1 class="gf-display">管理员总览</h1>
        <p class="dash__sub">设备库管理员</p>
      </div>
      <div class="dash__head-actions">
        <RouterLink class="gf-btn" to="/admin/assets">
          <AppIcon name="box" :size="14" />
          资产台账
        </RouterLink>
        <RouterLink class="gf-btn" to="/projects">
          <AppIcon name="inbox" :size="14" />
          项目
        </RouterLink>
      </div>
    </header>

    <StatePanel v-if="resource.skeleton.value" variant="loading" :rows="5" />

    <div v-else-if="awaiting" class="page-pending" aria-hidden="true" />

    <StatePanel
      v-else-if="isForbidden"
      variant="forbidden"
      reason="总览只对设备库管理员开放。"
      next="需要设备库管理员权限；请联系系统管理员调整角色后再查看。"
      :show-retry="false"
    />

    <StatePanel
      v-else-if="isEmpty"
      variant="empty"
      title="今日无待办"
      reason="四类待办都没有待处理项。"
      next="可以从近期项目进入「项目」，或到「资产台账」查看设备状态。"
      retry-label="打开项目"
      action-icon="arrow-right"
      @retry="$router.push('/projects')"
    />

    <template v-else>
      <section class="dash__section" aria-labelledby="dash-todo-title">
        <h2 id="dash-todo-title" class="gf-section-title">今日待办</h2>

        <p v-if="isError" class="dash__error" role="alert">
          <AppIcon name="alert" :size="16" />
          <span class="dash__error-body">
            <strong>待办统计加载失败</strong>
            <span>{{ resource.error.value?.message }}</span>
          </span>
          <button type="button" class="gf-btn gf-btn--sm" @click="resource.retry()">重试</button>
        </p>

        <ul class="todo-grid">
          <li v-for="card in cards" :key="card.key">
            <button
              v-if="card.action === 'drawer'"
              type="button"
              class="todo"
              :class="'todo--' + card.tone"
              :disabled="card.count === null"
              :title="card.count === null ? '统计失败，暂无计数' : undefined"
              @click="openDrawer(card.key)"
            >
              <span class="todo__count gf-num" :class="{ 'todo__count--missing': card.count === null }">
                {{ card.count === null ? '—' : card.count }}
              </span>
              <span class="todo__label">{{ card.label }}</span>
              <AppIcon class="todo__go" name="chevron-right" :size="14" />
            </button>
            <RouterLink
              v-else
              class="todo"
              :class="'todo--' + card.tone"
              :to="card.to"
            >
              <span class="todo__count gf-num" :class="{ 'todo__count--missing': card.count === null }">
                {{ card.count === null ? '—' : card.count }}
              </span>
              <span class="todo__label">{{ card.label }}</span>
              <AppIcon class="todo__go" name="chevron-right" :size="14" />
            </RouterLink>
          </li>
        </ul>
      </section>

      <div v-if="!isError" class="dash__cols">
        <section class="dash-card" aria-labelledby="dash-near-title">
          <header class="dash-card__head">
            <h2 id="dash-near-title" class="gf-section-title">近期项目</h2>
            <span class="dash-card__meta gf-num">{{ (view?.near ?? []).length }} 个</span>
          </header>

          <ul v-if="(view?.near ?? []).length > 0" class="proj-grid">
            <li v-for="row in view?.near ?? []" :key="row.project.project_id" class="proj">
              <div class="proj__top">
                <h3 class="proj__name">{{ row.project.name }}</h3>
                <span class="proj__code gf-mono">{{ row.project.project_code }}</span>
              </div>

              <div class="proj__badges">
                <StatusBadge
                  size="sm"
                  :tone="PROJECT_STATUS_TONE[row.project.project_status]"
                  :label="PROJECT_STATUS_LABELS[row.project.project_status]"
                />
                <StatusBadge
                  v-if="row.requestStatus"
                  size="sm"
                  :tone="REQUEST_STATUS_TONE[row.requestStatus]"
                  :label="'申请 · ' + REQUEST_STATUS_LABELS[row.requestStatus]"
                />
              </div>

              <dl class="proj__meta">
                <div>
                  <dt>档期</dt>
                  <dd class="gf-mono">
                    {{ formatDateRangeCompact(row.project.planned_start, row.project.planned_end) }}
                  </dd>
                </div>
                <div>
                  <dt>开机</dt>
                  <dd :class="{ 'is-soon': row.daysToStart <= 2 }">{{ startLabel(row) }}</dd>
                </div>
                <div>
                  <dt>负责人</dt>
                  <dd>{{ leadName(row.project) }}</dd>
                </div>
              </dl>

              <RouterLink
                class="gf-btn gf-btn--sm proj__cta"
                :to="'/projects?id=' + row.project.project_id"
              >
                查看详情
                <AppIcon name="arrow-right" :size="14" />
              </RouterLink>
            </li>
          </ul>

          <p v-else class="dash-card__empty">未来 {{ NEAR_WINDOW_DAYS }} 天没有开机的项目。</p>
        </section>

        <section class="dash-card" aria-labelledby="dash-status-title">
          <header class="dash-card__head">
            <h2 id="dash-status-title" class="gf-section-title">设备统计</h2>
            <span class="dash-card__meta gf-num">{{ totalAssets }} 台在册</span>
          </header>

          <div class="status-donut">
            <div class="status-donut__chart">
              <svg class="status-donut__svg" viewBox="0 0 140 140" aria-hidden="true" focusable="false">
                <circle class="status-donut__track" cx="70" cy="70" :r="RING_RADIUS" />
                <g transform="rotate(-90 70 70)">
                  <template v-for="slice in statusSlices" :key="slice.status">
                    <circle
                      v-if="slice.count > 0"
                      class="status-donut__slice"
                      :class="'status-donut__slice--' + slice.status"
                      cx="70"
                      cy="70"
                      :r="RING_RADIUS"
                      :stroke-dasharray="slice.dash"
                      :stroke-dashoffset="slice.offset"
                    />
                  </template>
                </g>
              </svg>
              <p class="status-donut__center" aria-hidden="true">
                <span class="status-donut__total gf-num">{{ totalAssets }}</span>
                <span class="status-donut__unit">台</span>
              </p>
            </div>
          </div>

          <TableRegion label="设备统计表" flat>
            <table class="gf-table dash-table">
              <thead>
                <tr>
                  <th scope="col">状态</th>
                  <th scope="col" class="dash-table__num">台数</th>
                  <th scope="col" class="dash-table__num">占比</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="slice in statusSlices"
                  :key="slice.status"
                  class="dash-table__row"
                  @click="openAssets"
                >
                  <td>
                    <RouterLink class="dash-table__status" to="/admin/assets" @click.stop>
                      <StatusBadge
                        :tone="PHYSICAL_STATUS_TONE[slice.status]"
                        :label="slice.label"
                        dot
                        size="sm"
                      />
                    </RouterLink>
                  </td>
                  <td class="gf-num dash-table__num">{{ slice.count }}</td>
                  <td class="gf-num dash-table__num">{{ slice.share }}</td>
                </tr>
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row">合计</th>
                  <td class="gf-num dash-table__num">{{ totalAssets }}</td>
                  <td class="gf-num dash-table__num">100%</td>
                </tr>
              </tfoot>
            </table>
          </TableRegion>
        </section>
      </div>
    </template>

    <Drawer
      v-model="pendingOpen"
      :title="'待审批申请 · ' + String(view?.pending.length ?? 0) + ' 项'"
      description="审批在「项目审批」中完成。"
      width="560px"
    >
      <StatePanel
        v-if="pendingGroups.length === 0"
        variant="empty"
        compact
        title="当前没有待审批批次"
        reason="当前没有待审批批次：可能刚在「项目审批」完成批准或驳回。"
        next="刷新页面，或到「项目」查看全部申请。"
        :show-retry="false"
      />
      <div v-else class="drill">
        <section v-for="group in pendingGroups" :key="group.project.project_id" class="drill__group">
          <header class="drill__head">
            <span class="gf-mono">{{ group.project.project_code }}</span>
            <span class="drill__name">{{ group.project.name }}</span>
            <StatusBadge
              :tone="PROJECT_STATUS_TONE[group.project.project_status]"
              :label="PROJECT_STATUS_LABELS[group.project.project_status]"
              size="sm"
            />
          </header>
          <ul class="drill__list">
            <li v-for="row in group.rows" :key="row.batch.request.request_id" class="drill__item">
              <div class="drill__line">
                <span class="gf-mono drill__code">{{ row.batch.request.request_id }}</span>
                <span class="drill__tag">{{ REQUEST_TYPE_LABELS[row.batch.request.request_type] }}</span>
                <StatusBadge
                  :tone="REQUEST_STATUS_TONE[row.batch.request.request_status]"
                  :label="REQUEST_STATUS_LABELS[row.batch.request.request_status]"
                  size="sm"
                />
                <span class="drill__spacer" />
                <span class="drill__meter gf-num">
                  已核查 {{ row.batch.review_done }} / {{ row.batch.review_total }}
                </span>
              </div>
              <div class="drill__line drill__line--meta">
                <span>提交 {{ stamp(row.batch.request.submitted_at) }}</span>
                <span class="drill__spacer" />
                <StatusBadge
                  :tone="row.batch.gate.ok ? 'success' : 'warning'"
                  :label="row.batch.gate.ok ? '门禁通过' : '门禁阻塞'"
                  size="sm"
                />
              </div>
              <p v-if="!row.batch.gate.ok" class="drill__gate">
                {{ row.batch.gate.items.filter((item) => !item.ok).map((item) => item.detail).join('；') }}
              </p>
              <RouterLink
                class="gf-btn gf-btn--sm drill__action"
                :to="'/admin/review?project=' + group.project.project_id"
              >
                去审批
                <AppIcon name="arrow-right" :size="14" />
              </RouterLink>
            </li>
          </ul>
        </section>
      </div>
      <template #footer>
        <p class="drill__foot">这里只查看明细；核查、批准、驳回都在「项目审批」完成。</p>
      </template>
    </Drawer>

    <Drawer
      v-model="checkoutOpen"
      :title="'今日待出库 · ' + String(view?.checkouts.length ?? 0) + ' 件'"
      width="560px"
    >
      <StatePanel
        v-if="checkoutGroups.length === 0"
        variant="empty"
        compact
        title="今日没有待出库明细"
        reason="没有明细的计划开始日等于今日，或该批次尚未批准。"
        next="到「交接台」查看其它项目的出库安排。"
        :show-retry="false"
      />
      <div v-else class="drill">
        <section v-for="group in checkoutGroups" :key="group.project.project_id" class="drill__group">
          <header class="drill__head">
            <span class="gf-mono">{{ group.project.project_code }}</span>
            <span class="drill__name">{{ group.project.name }}</span>
            <StatusBadge
              :tone="PROJECT_STATUS_TONE[group.project.project_status]"
              :label="PROJECT_STATUS_LABELS[group.project.project_status]"
              size="sm"
            />
          </header>
          <ul class="drill__list">
            <li v-for="row in group.rows" :key="row.line.line_id" class="drill__item">
              <div class="drill__line">
                <span class="gf-mono drill__code">{{ row.line.asset.asset_code }}</span>
                <span class="drill__name">{{ row.line.asset.type_name }}</span>
                <span class="drill__spacer" />
                <StatusBadge
                  :tone="LINE_STATUS_TONE[row.line.line_status]"
                  :label="LINE_STATUS_LABELS[row.line.line_status]"
                  size="sm"
                />
              </div>
              <div class="drill__line drill__line--meta">
                <span class="gf-mono">{{ row.line.planned_start }} ~ {{ row.line.planned_end }}</span>
                <span class="drill__spacer" />
                <span>{{ row.line.asset.storage_location }}</span>
              </div>
              <div class="drill__actions">
                <RouterLink
                  class="gf-btn gf-btn--sm"
                  :to="'/admin/handover?project=' + group.project.project_id"
                >
                  去交接台
                  <AppIcon name="arrow-right" :size="14" />
                </RouterLink>
                <RouterLink
                  class="gf-btn gf-btn--sm gf-btn--quiet"
                  :to="'/admin/assets/' + row.line.asset.asset_code"
                >
                  查看履历
                </RouterLink>
              </div>
            </li>
          </ul>
        </section>
      </div>
      <template #footer>
        <p class="drill__foot">出库点验与照片留证在「交接台」完成。</p>
      </template>
    </Drawer>
  </div>
</template>

<style scoped>
.dash {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xl);
}

.page-pending {
  min-height: 240px;
}

.dash__head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--gf-space-lg);
  flex-wrap: wrap;
}

.dash__titles {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.dash__sub {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.dash__head-actions {
  display: flex;
  gap: var(--gf-space-sm);
}

.dash__section {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.dash__error {
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
  padding: var(--gf-space-md) var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
}

.dash__error-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1 1 auto;
  min-width: 0;
  font-size: var(--gf-text-micro);
}

.dash__error-body span {
  color: var(--gf-color-ink-secondary);
}

/* ---------- Four compact task blocks ---------- */

.todo-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--gf-space-lg);
}

.todo {
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
  width: 100%;
  min-height: 64px;
  padding: var(--gf-space-md) var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-card);
  color: var(--gf-color-ink);
  text-align: left;
  text-decoration: none;
  transition: border-color var(--gf-duration-fast) var(--gf-ease-out),
    background-color var(--gf-duration-fast) var(--gf-ease-out);
}

.todo:hover:not(:disabled) {
  border-color: var(--gf-color-hairline-strong);
  background-color: var(--gf-color-surface-soft);
}

.todo--warning {
  --todo-ink: var(--gf-color-warning-ink);
}

.todo--info {
  --todo-ink: var(--gf-color-info);
}

.todo--danger {
  --todo-ink: var(--gf-color-danger);
}

.todo__count {
  flex: none;
  min-width: 1.1em;
  font-size: var(--gf-text-display);
  line-height: 1;
  font-weight: var(--gf-weight-semibold);
  color: var(--todo-ink);
  letter-spacing: var(--gf-tracking-display);
}

.todo__count--missing {
  color: var(--gf-color-ink-muted);
}

.todo__label {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-semibold);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.todo__go {
  color: var(--gf-color-ink-muted);
}

/* ---------- Two columns: recent projects (2/3) + device stats (1/3) ---------- */

.dash__cols {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
  gap: var(--gf-space-lg);
  align-items: start;
}

.dash-card {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  min-width: 0;
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-card);
}

.dash-card__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.dash-card__meta {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.dash-card__empty {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

/* ---------- Recent project cards ---------- */

.proj-grid {
  display: grid;
  /* Two cards at 1440; a card narrower than 260 would clip the date range, so the
     grid drops to one column instead of shrinking the facts. */
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: var(--gf-space-md);
}

.proj {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  min-width: 0;
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface);
}

.proj__top {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--gf-space-sm);
  min-width: 0;
}

.proj__name {
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-semibold);
  overflow-wrap: anywhere;
}

.proj__code {
  color: var(--gf-color-ink-secondary);
}

.proj__badges {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gf-space-xs);
}

.proj__meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.proj__meta > div {
  display: grid;
  grid-template-columns: 40px minmax(0, 1fr);
  align-items: baseline;
  gap: var(--gf-space-sm);
  min-width: 0;
}

.proj__meta dt {
  flex: none;
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.proj__meta dd {
  min-width: 0;
  margin: 0;
  overflow: hidden;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.proj__meta dd.is-soon {
  color: var(--gf-color-warning-ink);
  font-weight: var(--gf-weight-medium);
}

.proj__cta {
  align-self: flex-end;
}

/* ---------- Device status donut + table ---------- */

.status-donut {
  display: flex;
  justify-content: center;
  padding: var(--gf-space-xs) 0 var(--gf-space-sm);
}

.status-donut__chart {
  position: relative;
  width: 140px;
  height: 140px;
}

.status-donut__svg {
  width: 100%;
  height: 100%;
}

.status-donut__track,
.status-donut__slice {
  fill: none;
  stroke-width: 16;
}

.status-donut__track {
  stroke: var(--gf-color-surface-soft);
}

.status-donut__slice--available {
  stroke: var(--gf-color-success);
}

.status-donut__slice--in_use {
  stroke: var(--gf-color-info);
}

.status-donut__slice--awaiting_inspection {
  stroke: var(--gf-color-warning);
}

.status-donut__slice--under_repair {
  stroke: var(--gf-color-danger);
}

.status-donut__slice--retired {
  stroke: var(--gf-color-neutral);
}

.status-donut__center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0;
}

.status-donut__total {
  font-size: var(--gf-text-display);
  line-height: 1;
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink);
}

.status-donut__unit {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.dash-table {
  font-size: var(--gf-text-micro);
}

.dash-table__num {
  text-align: right;
}

.dash-table__row {
  cursor: pointer;
}

.dash-table__status {
  display: inline-flex;
  text-decoration: none;
}

.dash-table tfoot th,
.dash-table tfoot td {
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
  border-bottom: 0;
  background-color: transparent;
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink);
}

/* ---------- Drill drawers ---------- */

.drill {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
}

.drill__group {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.drill__head {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  padding-bottom: var(--gf-space-xs);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.drill__name {
  font-weight: var(--gf-weight-medium);
  color: var(--gf-color-ink);
}

.drill__list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.drill__item {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.drill__line {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
}

.drill__line--meta {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.drill__code {
  font-weight: var(--gf-weight-semibold);
}

.drill__tag {
  padding: 2px 6px;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface);
  border: var(--gf-border-width) solid var(--gf-color-hairline-strong);
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.drill__spacer {
  flex: 1 1 auto;
}

.drill__meter {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.drill__gate {
  font-size: var(--gf-text-badge);
  line-height: 1.5;
  color: var(--gf-color-danger);
}

.drill__actions {
  display: flex;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
}

.drill__action {
  align-self: flex-start;
}

.drill__foot {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

@media (max-width: 1279px) {
  .todo-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 1023px) {
  .dash__cols {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 768px) {
  .todo-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .proj-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .dash__head-actions {
    width: 100%;
  }

  .dash__head-actions .gf-btn {
    flex: 1 1 auto;
  }
}
</style>
