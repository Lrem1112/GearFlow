<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import StatePanel from '@/components/StatePanel.vue'
import DeviceLifecycleDialog from '@/components/assets/DeviceLifecycleDialog.vue'
import type { DeviceLifecycleKind } from '@/components/assets/DeviceLifecycleDialog.vue'
import { assetSrc } from '@/components/operations/evidence'
import EvidenceUploader from '@/components/operations/EvidenceUploader.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import ActionDialog from '@/components/review/ActionDialog.vue'
import TableRegion from '@/components/static/TableRegion.vue'
import { isConflictError } from '@/utils/errorCopy'
import { formatDateTime } from '@/utils/format'
import {
  amendInspection,
  completeRepair,
  getAsset,
  listAccounts,
  reportInternalDamage,
  retireDevice,
  reviewDisruptionRecovery,
  toApiError,
} from '@/api'
import { useResource } from '@/composables/useResource'
import { useUiStore } from '@/stores/ui'
import type {
  AssetDetail,
  AuditAction,
  DamageRecord,
  Evidence,
  EvidencePurpose,
  InspectionRecord,
  ResponsibilityKind,
  User,
} from '@/types/entities'
import {
  AUDIT_ACTION_LABELS,
  CATEGORY_LABELS,
  DAMAGE_SEVERITY_LABELS,
  DISRUPTION_STATUS_LABELS,
  DISRUPTION_STATUS_TONE,
  HANDOVER_KIND_LABELS,
  INSPECTION_RESULT_LABELS,
  INSPECTION_RESULT_TONE,
  PHYSICAL_STATUS_LABELS,
  PHYSICAL_STATUS_TONE,
  RESERVATION_STATUS_LABELS,
} from '@/types/labels'
import type { Tone } from '@/types/labels'

interface AssetHistoryData {
  detail: AssetDetail
  users: User[]
}

interface TimelineItem {
  id: string
  tag: string
  tone: Tone
  title: string
  at: string
  timeLabel: string
  actor: string
  detail: string
}

type TabKey = 'timeline' | 'handover' | 'inspection' | 'audit'

interface TabDef {
  key: TabKey
  label: string
}

const TABS: TabDef[] = [
  { key: 'timeline', label: '时间线' },
  { key: 'handover', label: '借还记录' },
  { key: 'inspection', label: '定损记录' },
  { key: 'audit', label: '审计条目' },
]

const EVIDENCE_LABELS: Record<EvidencePurpose, string> = {
  baseline: '入库基准图',
  handover_general: '交接总体照',
  inspection_general: '验收总体照',
  damage_closeup: '损坏特写',
}

const AUDIT_TONE: Record<AuditAction, Tone> = {
  create_project: 'info',
  submit: 'info',
  submit_supplement: 'info',
  update_pending_request: 'warning',
  resubmit: 'info',
  record_review: 'success',
  batch_review: 'success',
  propose_change: 'warning',
  confirm_change: 'warning',
  approve: 'success',
  reject: 'danger',
  cancel_line: 'neutral',
  checkout: 'info',
  emergency_swap: 'warning',
  receive: 'success',
  declare_return: 'warning',
  initiate_early_return: 'warning',
  accept_early_return: 'success',
  inspect: 'success',
  amend_inspection: 'info',
  close_loss: 'neutral',
  mark_completed: 'success',
  archive: 'neutral',
  create_asset: 'info',
  update_baseline: 'info',
  report_internal_damage: 'danger',
  mark_affected: 'danger',
  review_recovery: 'success',
  upsert_accessory: 'info',
  delete_accessory: 'neutral',
  update_type_specs: 'info',
  reopen_draft: 'warning',
  complete_repair: 'success',
  retire_device: 'neutral',
  create_account: 'info',
  update_account: 'info',
}

/** Actions already represented by structured records, so the timeline never repeats them. */
const COVERED_ACTIONS: AuditAction[] = ['checkout', 'receive', 'inspect', 'close_loss']

const ui = useUiStore()
const route = useRoute()

const code = computed(() => (typeof route.params.code === 'string' ? route.params.code : ''))

async function loadAsset(): Promise<AssetHistoryData> {
  const [detail, users] = await Promise.all([getAsset(code.value), listAccounts()])
  return { detail, users }
}

const resource = useResource(loadAsset)

watch(code, () => {
  void resource.load()
})

const view = computed(() => resource.data.value)
const detail = computed<AssetDetail | null>(() => view.value?.detail ?? null)
const forcedEmpty = computed(() => ui.mode === 'empty')
const isForbidden = computed(() => {
  const value = resource.error.value?.code
  return value === 'FORBIDDEN' || value === 'DEMO_FORBIDDEN'
})
const awaiting = computed(() => resource.pending.value && resource.data.value === null)
const isNotFound = computed(() => resource.error.value?.code === 'NOT_FOUND')
const isEmpty = computed(() => forcedEmpty.value)

function nameOf(userId: string | null): string {
  if (!userId) return '—'
  const user = view.value?.users.find((item) => item.user_id === userId)
  return user ? user.display_name : userId
}

const typeParams = computed<Array<{ key: string; value: string }>>(() =>
  Object.entries(detail.value?.type.fixed_category_attributes ?? {}).map(([key, value]) => ({
    key,
    value,
  })),
)

const currentReservation = computed(() => {
  const list = detail.value?.reservations ?? []
  return list.find((item) => item.reservation_status !== 'released') ?? list[0] ?? null
})

const timeline = computed<TimelineItem[]>(() => {
  const value = detail.value
  if (!value) return []
  const items: TimelineItem[] = []

  items.push({
    id: 'commission',
    tag: '入库',
    tone: 'neutral',
    title: '入库登记',
    at: value.asset.commissioned_at + 'T00:00:00+08:00',
    timeLabel: value.asset.commissioned_at,
    actor: '—',
    detail:
      '储位 ' +
      value.asset.storage_location +
      ' · 成色 ' +
      value.asset.condition +
      ' · SN ' +
      value.asset.serial_number,
  })

  for (const record of value.handovers) {
    items.push({
      id: record.record_id,
      tag: '借还',
      tone: record.kind === 'checkout' ? 'info' : 'success',
      title: record.kind === 'checkout' ? '出库交接' : '还库接收',
      at: record.occurred_at,
      timeLabel: formatDateTime(record.occurred_at),
      actor: record.operator_name,
      detail:
        (record.location_description ?? '未记录位置') +
        (record.evidence_id ? ' · 证据 ' + record.evidence_id : ''),
    })
  }

  for (const record of value.inspections) {
    if (record.version > 1) {
      items.push({
        id: record.inspection_id,
        tag: '修订',
        tone: 'info',
        title: `验收资料修订 v${record.version}`,
        at: record.amended_at ?? record.inspected_at,
        timeLabel: formatDateTime(record.amended_at ?? record.inspected_at),
        actor: record.amended_by_name ?? nameOf(record.amended_by ?? null),
        detail:
          (record.amend_reason || '补充验收资料') +
          (record.damage
            ? ` · 责任：${
                record.damage.responsibility_kind === 'no_fault'
                  ? '无过失 / 自然损耗'
                  : nameOf(record.damage.responsible_user_id)
              }`
            : ''),
      })
      continue
    }
    items.push({
      id: record.inspection_id,
      tag: '验收',
      tone: record.result === 'intact' ? 'success' : 'danger',
      title: record.result === 'intact' ? '完好验收' : '异常验收',
      at: record.inspected_at,
      timeLabel: formatDateTime(record.inspected_at),
      actor: record.inspector_name,
      detail: record.note || '未填写验收说明',
    })
    if (record.damage) {
      items.push({
        id: record.damage.damage_id,
        tag: '定损',
        tone: 'danger',
        title: '定损 · ' + DAMAGE_SEVERITY_LABELS[record.damage.severity],
        at: record.damage.created_at,
        timeLabel: formatDateTime(record.damage.created_at),
        actor: record.inspector_name,
        detail:
          record.damage.description +
          ' · 责任：' +
          (record.damage.responsibility_kind === 'no_fault'
            ? '无过失 / 自然损耗'
            : nameOf(record.damage.responsible_user_id)),
      })
    }
  }

  if (value.loss_closure) {
    items.push({
      id: value.loss_closure.closure_id,
      tag: '遗失',
      tone: 'neutral',
      title: '遗失关闭',
      at: value.loss_closure.confirmed_at ?? '',
      timeLabel: value.loss_closure.confirmed_at
        ? formatDateTime(value.loss_closure.confirmed_at)
        : '待确认',
      actor: nameOf(value.loss_closure.admin_id),
      detail:
        value.loss_closure.reason +
        ' · 负责人确认：' +
        nameOf(value.loss_closure.lead_id) +
        ' · 编号永久保留',
    })
  }

  for (const entry of value.audit) {
    if (COVERED_ACTIONS.includes(entry.action)) continue
    items.push({
      id: entry.audit_id,
      tag: '审计',
      tone: AUDIT_TONE[entry.action] ?? 'neutral',
      title: AUDIT_ACTION_LABELS[entry.action],
      at: entry.occurred_at,
      timeLabel: formatDateTime(entry.occurred_at),
      actor: nameOf(entry.actor_id),
      detail: entry.note || '未填写备注',
    })
  }

  return items.sort((a, b) => b.at.localeCompare(a.at))
})

const hasFlow = computed(() => {
  const value = detail.value
  if (!value) return false
  return value.handovers.length + value.inspections.length + value.audit.length > 0
})

/** A.7: show an「历史不完整」marker instead of inventing the missing record. */
const gaps = computed<string[]>(() => {
  const value = detail.value
  if (!value) return []
  const list: string[] = []
  const hasCheckout = value.handovers.some((record) => record.kind === 'checkout')
  const hasReceive = value.handovers.some((record) => record.kind === 'receive')
  const hasAbnormal = value.inspections.some((record) => record.result === 'abnormal')
  const hasInternalDamage = value.audit.some((entry) => entry.action === 'report_internal_damage')
  if (value.asset.physical_status === 'in_use' && !hasCheckout) {
    list.push('状态为使用中，但缺少出库交接记录')
  }
  if (value.asset.physical_status === 'awaiting_inspection' && !hasReceive) {
    list.push('状态为待验收，但缺少还库接收记录')
  }
  if (value.inspections.length > 0 && !hasReceive) {
    list.push('存在验收记录，但缺少还库接收记录')
  }
  if (value.asset.physical_status === 'under_repair' && !hasAbnormal && !hasInternalDamage) {
    list.push('状态为待维修，但缺少异常验收或库内损坏记录')
  }
  if (value.loss_closure && !hasCheckout) {
    list.push('遗失关闭前缺少出库交接记录')
  }
  if (value.loss_closure && !value.audit.some((entry) => entry.action === 'close_loss')) {
    list.push('存在遗失关闭记录，但审计缺少 close_loss 条目')
  }
  return list
})

const activeTab = ref<TabKey>('timeline')

function selectTab(key: TabKey): void {
  activeTab.value = key
}

function onTabKeydown(event: KeyboardEvent, key: TabKey): void {
  const index = TABS.findIndex((tab) => tab.key === key)
  let next = index
  if (event.key === 'ArrowRight') next = (index + 1) % TABS.length
  else if (event.key === 'ArrowLeft') next = (index - 1 + TABS.length) % TABS.length
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = TABS.length - 1
  else return
  event.preventDefault()
  const target = TABS[next]
  if (!target) return
  activeTab.value = target.key
  const element = document.getElementById('p5-tab-' + target.key)
  element?.focus()
}

const handovers = computed(() => detail.value?.handovers ?? [])
const inspections = computed(() => detail.value?.inspections ?? [])
const audit = computed(() => detail.value?.audit ?? [])
const evidence = computed(() => detail.value?.evidence ?? [])

const errorTitle = computed(() =>
  isNotFound.value ? '设备 ' + code.value + ' 不存在' : '履历加载失败',
)
const errorReason = computed(() => {
  if (isNotFound.value) {
    return '资产编号不在台账中：可能是编号输入有误，或该设备从未入库。'
  }
  return resource.error.value?.message ?? '服务暂时没有返回结果。'
})
const errorNext = computed(() =>
  isNotFound.value
    ? '回到资产台账重新选择；已弃用的编号仍可查，编号不会复用。'
    : '重试一次；若仍失败，请联系系统管理员检查数据服务。',
)

/* 状态登记：与 P2 共享后端命令 */
const lifecycle = ref<DeviceLifecycleKind | null>(null)
const lifecycleNote = ref('')
const obsoleteConfirmed = ref(false)
const lifecycleBusy = ref(false)
const lifecycleError = ref('')

const openDisruptions = computed(() =>
  (detail.value?.disruptions ?? []).filter((item) => item.status === 'open'),
)
const hasStatusActions = computed(() => {
  const status = detail.value?.asset.physical_status
  return (
    status === 'under_repair' ||
    status === 'available' ||
    status === 'retired' ||
    openDisruptions.value.length > 0
  )
})
const pendingValidReservations = computed(
  () => (detail.value?.reservations ?? []).filter((item) => item.reservation_status === 'valid').length,
)

function openLifecycle(kind: DeviceLifecycleKind): void {
  lifecycle.value = kind
  lifecycleNote.value = ''
  obsoleteConfirmed.value = false
  lifecycleError.value = ''
}

async function submitLifecycle(): Promise<void> {
  const asset = detail.value?.asset
  if (!asset || !lifecycle.value || lifecycleBusy.value) return
  if (!lifecycleNote.value.trim()) {
    lifecycleError.value = '请填写说明或原因'
    return
  }
  if (lifecycle.value === 'obsolete' && !obsoleteConfirmed.value) {
    lifecycleError.value = '请先勾选二次确认：非损坏性淘汰后不可恢复'
    return
  }
  lifecycleBusy.value = true
  try {
    const note = lifecycleNote.value.trim()
    if (lifecycle.value === 'repair') {
      await completeRepair(asset.instance_id, note)
    } else if (lifecycle.value === 'internal_damage') {
      await reportInternalDamage(asset.instance_id, { reason: note })
    } else {
      await retireDevice(asset.instance_id, { kind: lifecycle.value, reason: note })
    }
    lifecycle.value = null
    await resource.load()
  } catch (caught) {
    lifecycleError.value = toApiError(caught).message
  } finally {
    lifecycleBusy.value = false
  }
}

/* ISSUE-17 受阻预约复核放行 */
const recoveryBusyId = ref<string | null>(null)
const recoveryError = ref('')

async function recoverDisruption(disruptionId: string): Promise<void> {
  if (recoveryBusyId.value) return
  recoveryBusyId.value = disruptionId
  recoveryError.value = ''
  try {
    await reviewDisruptionRecovery(disruptionId)
    await resource.load()
  } catch (caught) {
    recoveryError.value = toApiError(caught).message
  } finally {
    recoveryBusyId.value = null
  }
}

/* ISSUE-06 验收历史资料追加修订（严禁修改 result / severity） */
type InspectionView = InspectionRecord & {
  inspector_name: string
  amended_by_name?: string | null
  damage: DamageRecord | null
}
const amendTarget = ref<InspectionView | null>(null)
const amendReason = ref('')
const amendNote = ref('')
const amendDescription = ref('')
const amendRespKind = ref<ResponsibilityKind>('no_fault')
const amendRespUserId = ref('')
const amendEvidence = ref<Evidence[]>([])
const amendBusy = ref(false)
const amendError = ref('')

const enabledUsers = computed(() =>
  (view.value?.users ?? []).filter((user) => user.enabled && user.system_role !== 'system_admin'),
)

function openAmend(record: InspectionView): void {
  amendTarget.value = record
  amendReason.value = ''
  amendNote.value = record.note
  amendDescription.value = record.damage?.description ?? ''
  amendRespKind.value = record.damage?.responsibility_kind ?? 'no_fault'
  amendRespUserId.value = record.damage?.responsible_user_id ?? ''
  amendEvidence.value = []
  amendError.value = ''
}

async function submitAmend(): Promise<void> {
  const target = amendTarget.value
  if (!target || amendBusy.value) return
  if (!amendReason.value.trim()) {
    amendError.value = '请填写资料修订原因'
    return
  }
  amendBusy.value = true
  amendError.value = ''
  try {
    await amendInspection(target.inspection_id, {
      expected_version: target.version,
      reason: amendReason.value.trim(),
      note: amendNote.value.trim() || undefined,
      description: target.damage ? amendDescription.value.trim() : undefined,
      responsibility_kind: target.damage ? amendRespKind.value : undefined,
      responsible_user_id:
        target.damage && amendRespKind.value === 'user' ? amendRespUserId.value || null : null,
      supplement_evidence_ids: amendEvidence.value.map((item) => item.evidence_id),
    })
    amendTarget.value = null
    await resource.load()
  } catch (caught) {
    const error = toApiError(caught)
    amendError.value = error.message
    if (isConflictError(error)) await resource.load()
  } finally {
    amendBusy.value = false
  }
}
</script>

<template>
  <div class="gf-page history" :data-ready="resource.ready.value ? 'true' : 'false'" data-screen="P5">
    <header class="history__head">
      <div class="history__titles">
        <h1 class="gf-display">设备履历</h1>
        <p class="history__sub">
          设备编号 <span class="gf-mono">{{ code || '未指定编号' }}</span>
          <template v-if="detail"> · 型号 {{ detail.asset.type_name }}</template>
        </p>
      </div>
      <RouterLink class="gf-btn" to="/admin/assets">
        <AppIcon name="box" :size="14" />
        资产台账
      </RouterLink>
    </header>

    <StatePanel v-if="resource.skeleton.value" variant="loading" :rows="6" />

    <div v-else-if="awaiting" class="page-pending" aria-hidden="true" />

    <StatePanel
      v-else-if="isForbidden"
      variant="forbidden"
      reason="设备履历只对设备库管理员开放。"
      next="需要设备库管理员权限；请联系系统管理员调整角色后再查看。"
      :show-retry="false"
    />

    <template v-else-if="resource.error.value">
      <StatePanel
        variant="error"
        :title="errorTitle"
        :reason="errorReason"
        :next="errorNext"
        @retry="resource.retry()"
      />
      <div class="history__links">
        <RouterLink class="gf-btn gf-btn--sm" to="/admin/assets">返回资产台账</RouterLink>
      </div>
    </template>

    <StatePanel
      v-else-if="isEmpty"
      variant="empty"
      title="尚无流转记录，入库后开始计时"
      reason="该设备还没有借出、验收或审计记录；页面不会补造历史。"
      next="回到资产台账查看其它设备，或等首次出库后回到本页。"
      retry-label="打开资产台账"
      action-icon="arrow-right"
      @retry="$router.push('/admin/assets')"
    />

    <template v-else-if="detail">
      <div class="history__top">
        <section class="summary" aria-labelledby="history-summary-title">
          <header class="summary__head">
            <div class="summary__id">
              <h2 id="history-summary-title" class="summary__code gf-mono">
                {{ detail.asset.asset_code }}
              </h2>
              <p class="summary__model">{{ detail.asset.type_name }}</p>
            </div>
            <div class="summary__badges">
              <span class="summary__category">{{ CATEGORY_LABELS[detail.asset.category_code] }}</span>
              <StatusBadge
                :tone="PHYSICAL_STATUS_TONE[detail.asset.physical_status]"
                :label="PHYSICAL_STATUS_LABELS[detail.asset.physical_status]"
                dot
              />
            </div>
          </header>

          <dl class="summary__facts">
            <div class="summary__fact">
              <dt>储位</dt>
              <dd>{{ detail.asset.storage_location }}</dd>
            </div>
            <div class="summary__fact">
              <dt>成色</dt>
              <dd>{{ detail.asset.condition }}</dd>
            </div>
            <div class="summary__fact">
              <dt>出厂序列号</dt>
              <dd class="gf-mono">{{ detail.asset.serial_number }}</dd>
            </div>
            <div class="summary__fact">
              <dt>入库日期</dt>
              <dd class="gf-mono">{{ detail.asset.commissioned_at }}</dd>
            </div>
            <div class="summary__fact">
              <dt>当前档期</dt>
              <dd class="gf-mono">
                <template v-if="currentReservation">
                  {{ currentReservation.start_date }} ~ {{ currentReservation.end_date }}
                  <span class="summary__reservation">
                    {{ RESERVATION_STATUS_LABELS[currentReservation.reservation_status] }}
                  </span>
                </template>
                <template v-else>无占用</template>
              </dd>
            </div>
            <div class="summary__fact">
              <dt>借还 / 验收</dt>
              <dd class="gf-num">
                {{ handovers.length }} 次 / {{ inspections.length }} 次
              </dd>
            </div>
          </dl>

          <section class="summary__params" aria-labelledby="history-params-title">
            <h3 id="history-params-title" class="summary__label">型号参数</h3>
            <dl class="summary__param-grid">
              <div v-for="param in typeParams" :key="param.key" class="summary__param">
                <dt>{{ param.key }}</dt>
                <dd>{{ param.value }}</dd>
              </div>
            </dl>
          </section>

          <p v-if="detail.asset.note" class="summary__note">{{ detail.asset.note }}</p>
        </section>

        <div class="history__side">
          <section v-if="hasStatusActions" class="ops" aria-labelledby="history-ops-title">
            <header class="ops__head">
              <h2 id="history-ops-title" class="gf-section-title">状态登记</h2>
            </header>

            <div class="ops__list">
              <button
                v-if="detail.asset.physical_status === 'under_repair'"
                type="button"
                class="gf-btn gf-btn--sm"
                @click="openLifecycle('repair')"
              >
                维修完成登记
              </button>
              <button
                v-if="detail.asset.physical_status === 'under_repair'"
                type="button"
                class="gf-btn gf-btn--sm gf-btn--danger"
                @click="openLifecycle('damage_scrap')"
              >
                损坏报废
              </button>
              <button
                v-if="detail.asset.physical_status === 'available'"
                type="button"
                class="gf-btn gf-btn--sm"
                @click="openLifecycle('internal_damage')"
              >
                库内损坏登记
              </button>
              <button
                v-if="detail.asset.physical_status === 'available'"
                type="button"
                class="gf-btn gf-btn--sm gf-btn--danger"
                @click="openLifecycle('obsolete')"
              >
                非损坏性淘汰
              </button>
              <p v-if="detail.asset.physical_status === 'retired'" class="ops__note">
                该设备已弃用：编号已锁定，历史记录与事故卷宗永久保留。
              </p>
            </div>

            <div v-if="openDisruptions.length > 0" class="ops__disruptions">
              <h3 class="ops__title">受阻未来预约</h3>
              <ul class="ops__disruption-list">
                <li v-for="item in openDisruptions" :key="item.disruption_id" class="ops__disruption">
                  <div class="ops__disruption-meta">
                    <StatusBadge
                      :tone="DISRUPTION_STATUS_TONE[item.status]"
                      :label="DISRUPTION_STATUS_LABELS[item.status]"
                      size="sm"
                    />
                    <strong>{{ item.project_name }}（{{ item.project_code }}）</strong>
                    <span class="gf-mono">{{ item.planned_start }} → {{ item.planned_end }}</span>
                  </div>
                  <p class="gf-hint">{{ item.reason }}</p>
                  <button
                    v-if="detail.asset.physical_status === 'available'"
                    type="button"
                    class="gf-btn gf-btn--sm"
                    :disabled="recoveryBusyId === item.disruption_id"
                    @click="recoverDisruption(item.disruption_id)"
                  >
                    {{ recoveryBusyId === item.disruption_id ? '复核中…' : '复核放行原预约' }}
                  </button>
                </li>
              </ul>
              <p v-if="recoveryError" class="gf-invalid" role="alert">{{ recoveryError }}</p>
            </div>
          </section>

          <section class="ops" aria-labelledby="history-evidence-title">
            <header class="ops__head">
              <h2 id="history-evidence-title" class="gf-section-title">留证照片</h2>
            </header>
            <ul v-if="evidence.length > 0" class="evidence">
              <li v-for="item in evidence" :key="item.evidence_id" class="evidence__item">
                <img
                  class="evidence__thumb"
                  :src="assetSrc(item.object_reference, item.evidence_id)"
                  :alt="EVIDENCE_LABELS[item.purpose]"
                  loading="lazy"
                />
                <span class="evidence__purpose">{{ EVIDENCE_LABELS[item.purpose] }}</span>
                <span class="evidence__time gf-mono">{{ item.uploaded_at.slice(0, 10) }}</span>
              </li>
            </ul>
            <p v-else class="ops__note">暂无留证照片。</p>
          </section>
        </div>
      </div>

      <p v-if="gaps.length > 0" class="gaps" role="note">
        <AppIcon name="alert" :size="16" />
        <span class="gaps__body">
          <strong>历史不完整</strong>
          <span v-for="gap in gaps" :key="gap" class="gaps__line">{{ gap }}</span>
        </span>
      </p>

      <section class="records" aria-labelledby="history-records-title">
        <header class="records__head">
          <h2 id="history-records-title" class="gf-section-title">流转记录</h2>
          <div class="records__tabs" role="tablist" aria-label="设备记录视图">
            <button
              v-for="tab in TABS"
              :id="'p5-tab-' + tab.key"
              :key="tab.key"
              type="button"
              role="tab"
              class="records__tab"
              :class="{ 'is-active': activeTab === tab.key }"
              :aria-selected="activeTab === tab.key"
              :tabindex="activeTab === tab.key ? 0 : -1"
              @click="selectTab(tab.key)"
              @keydown="onTabKeydown($event, tab.key)"
            >
              {{ tab.label }}
            </button>
          </div>
        </header>

        <div
          v-if="activeTab === 'timeline'"
          id="p5-panel-timeline"
          role="tabpanel"
          aria-labelledby="p5-tab-timeline"
          tabindex="0"
          class="records__panel"
        >
          <ol v-if="timeline.length > 0" class="timeline">
            <li v-for="item in timeline" :key="item.id" class="timeline__item">
              <span class="timeline__rail" aria-hidden="true">
                <span class="timeline__dot" :class="'timeline__dot--' + item.tone" />
              </span>
              <div class="timeline__body">
                <div class="timeline__meta">
                  <span class="gf-mono timeline__time">{{ item.timeLabel }}</span>
                  <span class="timeline__tag">{{ item.tag }}</span>
                  <span class="timeline__actor">{{ item.actor }}</span>
                </div>
                <p class="timeline__title">{{ item.title }}</p>
                <p class="timeline__detail">{{ item.detail }}</p>
              </div>
            </li>
          </ol>
          <p v-if="!hasFlow" class="records__empty">
            尚无借还 / 验收记录，入库后开始计时。下一步：到「交接台」确认首次出库。
          </p>
        </div>

        <div
          v-else-if="activeTab === 'handover'"
          id="p5-panel-handover"
          role="tabpanel"
          aria-labelledby="p5-tab-handover"
          tabindex="0"
          class="records__panel"
        >
          <TableRegion v-if="handovers.length > 0" label="借还交接记录表" flat>
            <table class="gf-table records__table">
              <thead>
                <tr>
                  <th scope="col">类型</th>
                  <th scope="col">时间</th>
                  <th scope="col">操作人</th>
                  <th scope="col">位置 / 证据</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="record in handovers" :key="record.record_id">
                  <td>{{ HANDOVER_KIND_LABELS[record.kind] }}</td>
                  <td class="gf-mono">{{ formatDateTime(record.occurred_at) }}</td>
                  <td>{{ record.operator_name }}</td>
                  <td class="records__wrap">
                    {{ record.location_description ?? '未记录位置' }}
                    <span v-if="record.evidence_id" class="gf-mono records__evidence">
                      {{ record.evidence_id }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </TableRegion>
          <p v-else class="records__empty">
            没有交接记录。下一步：在「交接台」完成出库点验后，这里会出现第一条出库记录。
          </p>
        </div>

        <div
          v-else-if="activeTab === 'inspection'"
          id="p5-panel-inspection"
          role="tabpanel"
          aria-labelledby="p5-tab-inspection"
          tabindex="0"
          class="records__panel"
        >
          <TableRegion v-if="inspections.length > 0" label="验收与定损记录表" flat>
            <table class="gf-table records__table">
              <thead>
                <tr>
                  <th scope="col">时间</th>
                  <th scope="col">版本</th>
                  <th scope="col">结论</th>
                  <th scope="col">损坏等级</th>
                  <th scope="col">责任</th>
                  <th scope="col">描述与修订说明</th>
                  <th scope="col">验收 / 修订人</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="record in inspections" :key="record.inspection_id">
                  <td class="gf-mono">{{ formatDateTime(record.amended_at ?? record.inspected_at) }}</td>
                  <td>
                    <span class="gf-mono">v{{ record.version }}</span>
                    <StatusBadge
                      v-if="record.is_current"
                      tone="info"
                      label="当前"
                      size="sm"
                    />
                    <span v-else class="records__muted">历史</span>
                  </td>
                  <td>
                    <StatusBadge
                      :tone="INSPECTION_RESULT_TONE[record.result]"
                      :label="INSPECTION_RESULT_LABELS[record.result]"
                      size="sm"
                    />
                  </td>
                  <td>
                    <StatusBadge
                      v-if="record.damage"
                      :tone="record.damage.severity === 'severe' ? 'danger' : 'warning'"
                      :label="DAMAGE_SEVERITY_LABELS[record.damage.severity]"
                      size="sm"
                    />
                    <span v-else class="records__muted">—</span>
                  </td>
                  <td>
                    <template v-if="record.damage">
                      {{
                        record.damage.responsibility_kind === 'no_fault'
                          ? '无过失 / 自然损耗'
                          : nameOf(record.damage.responsible_user_id)
                      }}
                    </template>
                    <span v-else class="records__muted">—</span>
                  </td>
                  <td class="records__wrap">
                    <p>{{ record.damage?.description ?? record.note ?? '—' }}</p>
                    <p v-if="record.amend_reason" class="gf-hint">
                      修订理由：{{ record.amend_reason }}
                    </p>
                  </td>
                  <td>
                    {{ record.inspector_name }}
                    <template v-if="record.amended_by_name">
                      <br />
                      <span class="gf-hint">修订：{{ record.amended_by_name }}</span>
                    </template>
                  </td>
                  <td>
                    <button
                      v-if="record.is_current"
                      type="button"
                      class="gf-btn gf-btn--sm"
                      @click="openAmend(record)"
                    >
                      追加资料修订
                    </button>
                    <span v-else class="records__muted">已归档前序</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </TableRegion>
          <p v-else class="records__empty">
            没有验收记录。下一步：在「归还验收」提交完好或异常验收后，这里会出现定损明细。
          </p>
        </div>

        <div
          v-else
          id="p5-panel-audit"
          role="tabpanel"
          aria-labelledby="p5-tab-audit"
          tabindex="0"
          class="records__panel"
        >
          <TableRegion v-if="audit.length > 0" label="审计条目表" flat>
            <table class="gf-table records__table">
              <thead>
                <tr>
                  <th scope="col">时间</th>
                  <th scope="col">动作</th>
                  <th scope="col">操作人</th>
                  <th scope="col">对象</th>
                  <th scope="col">备注</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="entry in audit" :key="entry.audit_id">
                  <td class="gf-mono">{{ formatDateTime(entry.occurred_at) }}</td>
                  <td>{{ AUDIT_ACTION_LABELS[entry.action] }}</td>
                  <td>{{ nameOf(entry.actor_id) }}</td>
                  <td class="gf-mono">{{ entry.target_id }}</td>
                  <td class="records__wrap">{{ entry.note || '—' }}</td>
                </tr>
              </tbody>
            </table>
          </TableRegion>
          <p v-else class="records__empty">
            没有审计条目。下一步：任何核查、批准、出库或验收动作都会写入审计，先完成一次借还流程。
          </p>
        </div>
      </section>
    </template>

    <DeviceLifecycleDialog
      v-model:kind="lifecycle"
      v-model:note="lifecycleNote"
      v-model:confirmed="obsoleteConfirmed"
      :asset-code="detail?.asset.asset_code ?? ''"
      :type-name="detail?.asset.type_name ?? ''"
      :pending-reservations="pendingValidReservations"
      :busy="lifecycleBusy"
      :error="lifecycleError"
      input-id="p5-lifecycle-note"
      :show-descriptions="false"
      @confirm="submitLifecycle"
    />

    <ActionDialog
      :model-value="amendTarget !== null"
      title="追加验收历史资料修订"
      :description="
        amendTarget
          ? `基于 v${amendTarget.version} 追加新版本（仅补充说明、责任或补充照片，严禁修改完好/异常结论与损坏等级）`
          : ''
      "
      confirm-label="提交追加修订"
      :busy="amendBusy"
      @update:model-value="amendTarget = null"
      @confirm="submitAmend"
    >
      <div class="gf-field">
        <label class="gf-label" for="p5-amend-reason">修订理由（必填）</label>
        <input
          id="p5-amend-reason"
          v-model="amendReason"
          class="gf-input"
          placeholder="例如：补充特写照片并更正责任人记录"
        />
      </div>
      <div class="gf-field">
        <label class="gf-label" for="p5-amend-note">补充备注</label>
        <textarea id="p5-amend-note" v-model="amendNote" class="gf-textarea" rows="2" />
      </div>
      <template v-if="amendTarget?.damage">
        <div class="gf-field">
          <label class="gf-label" for="p5-amend-desc">损坏描述</label>
          <textarea id="p5-amend-desc" v-model="amendDescription" class="gf-textarea" rows="2" />
        </div>
        <div class="gf-field">
          <label class="gf-label" for="p5-amend-resp-kind">责任结论</label>
          <select id="p5-amend-resp-kind" v-model="amendRespKind" class="gf-select">
            <option value="no_fault">无过失 / 自然损耗</option>
            <option value="user">指定具体责任人</option>
          </select>
        </div>
        <div v-if="amendRespKind === 'user'" class="gf-field">
          <label class="gf-label" for="p5-amend-resp-user">具体责任人</label>
          <select id="p5-amend-resp-user" v-model="amendRespUserId" class="gf-select">
            <option value="">请选择责任人</option>
            <option v-for="u in enabledUsers" :key="u.user_id" :value="u.user_id">
              {{ u.display_name }}
            </option>
          </select>
        </div>
      </template>
      <div class="gf-field">
        <span class="gf-label">补充证据照片（可选）</span>
        <EvidenceUploader
          v-model="amendEvidence"
          :purpose="amendTarget?.damage ? 'damage_closeup' : 'inspection_general'"
          label="补充证据"
          hint="补充照片不会覆盖首次验收已绑定的历史证据。"
          :max="3"
        />
      </div>
      <p v-if="amendError" class="gf-invalid" role="alert">{{ amendError }}</p>
    </ActionDialog>
  </div>
</template>

<style scoped>
.history {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
}

.page-pending {
  min-height: 280px;
}

.history__head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--gf-space-lg);
  flex-wrap: wrap;
}

.history__titles {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.history__sub {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.history__sub .gf-mono {
  color: var(--gf-color-ink);
}

.history__links {
  display: flex;
  gap: var(--gf-space-sm);
}

.history__top {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  gap: var(--gf-space-lg);
  align-items: start;
}

.history__side {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  min-width: 0;
}

/* ---------- Summary ---------- */

.summary {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-card);
}

.summary__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
}

.summary__id {
  display: flex;
  align-items: baseline;
  gap: var(--gf-space-md);
  min-width: 0;
}

.summary__code {
  font-size: var(--gf-text-display);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: -0.01em;
  color: var(--gf-color-ink);
}

.summary__model {
  font-size: var(--gf-text-body);
  color: var(--gf-color-ink-secondary);
}

.summary__badges {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
}

.summary__category {
  padding: 2px 6px;
  border: var(--gf-border-width) solid var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-xs);
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.summary__facts {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--gf-space-md);
  margin: 0;
  padding-top: var(--gf-space-md);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.summary__fact {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.summary__fact dt {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.summary__fact dd {
  margin: 0;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
  overflow-wrap: anywhere;
}

.summary__reservation {
  color: var(--gf-color-ink-secondary);
}

.summary__params {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding-top: var(--gf-space-md);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.summary__label {
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  color: var(--gf-color-ink-secondary);
}

.summary__param-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--gf-space-md);
  margin: 0;
}

.summary__param {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.summary__param dt {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.summary__param dd {
  margin: 0;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
  overflow-wrap: anywhere;
}

.summary__note {
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

/* ---------- Operations ---------- */

.ops {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-card);
}

.ops__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
}

.ops__list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

.ops__title {
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  color: var(--gf-color-ink-secondary);
}

.ops__note {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
  line-height: 1.5;
}

.ops__evidence {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding-top: var(--gf-space-md);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.evidence {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(104px, 1fr));
  gap: var(--gf-space-sm);
}

.evidence__item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  font-size: var(--gf-text-badge);
}

.evidence__thumb {
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
}

.evidence__purpose {
  color: var(--gf-color-ink);
  line-height: 1.3;
}

.evidence__time {
  color: var(--gf-color-ink-muted);
}

/* ---------- Gaps ---------- */

.gaps {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md) var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.gaps__body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: var(--gf-text-badge);
  line-height: 1.5;
}

/* ---------- Records ---------- */

.records {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-card);
}

.records__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-md);
  flex-wrap: wrap;
}

.records__tabs {
  display: inline-flex;
  gap: 2px;
  padding: 2px;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.records__tab {
  min-height: var(--gf-control-height-sm);
  padding: 0 var(--gf-space-md);
  border: 0;
  border-radius: var(--gf-radius-xs);
  background: none;
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-medium);
}

.records__tab:hover {
  color: var(--gf-color-ink);
}

.records__tab.is-active {
  background-color: var(--gf-color-surface);
  color: var(--gf-color-ink);
  box-shadow: var(--gf-shadow-card);
}

.records__panel:focus-visible {
  outline-offset: 4px;
}

.records__table caption {
  padding: 0 0 var(--gf-space-sm);
}

.records__table th,
.records__table td {
  height: auto;
  padding-top: var(--gf-space-sm);
  padding-bottom: var(--gf-space-sm);
  vertical-align: top;
}

.records__wrap {
  white-space: normal;
  max-width: 34ch;
}

.records__muted {
  color: var(--gf-color-ink-muted);
}

.records__evidence {
  margin-left: var(--gf-space-sm);
  color: var(--gf-color-ink-secondary);
}

.records__empty {
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) dashed var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-sm);
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  line-height: 1.55;
}

/* ---------- Timeline ---------- */

.timeline {
  display: flex;
  flex-direction: column;
}

.timeline__item {
  display: flex;
  gap: var(--gf-space-md);
}

.timeline__rail {
  position: relative;
  display: flex;
  justify-content: center;
  width: var(--gf-space-lg);
  flex: none;
}

.timeline__rail::before {
  content: '';
  position: absolute;
  top: 0;
  bottom: 0;
  width: var(--gf-border-width);
  background-color: var(--gf-color-hairline);
}

.timeline__item:first-child .timeline__rail::before {
  top: var(--gf-space-sm);
}

.timeline__item:last-child .timeline__rail::before {
  bottom: calc(100% - 12px);
}

.timeline__dot {
  position: relative;
  margin-top: var(--gf-space-xs);
  width: var(--gf-space-sm);
  height: var(--gf-space-sm);
  border-radius: var(--gf-radius-pill);
  border: var(--gf-border-width) solid var(--gf-color-surface);
  background-color: var(--gf-color-neutral);
  box-shadow: 0 0 0 var(--gf-border-width) var(--gf-color-hairline);
}

.timeline__dot--success {
  background-color: var(--gf-color-success);
}

.timeline__dot--info {
  background-color: var(--gf-color-info);
}

.timeline__dot--warning {
  background-color: var(--gf-color-warning);
}

.timeline__dot--danger {
  background-color: var(--gf-color-danger);
}

.timeline__body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1 1 auto;
  min-width: 0;
  padding: 0 0 var(--gf-space-md);
}

.timeline__meta {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
}

.timeline__time {
  color: var(--gf-color-ink-secondary);
}

.timeline__tag {
  padding: 2px 6px;
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.timeline__actor {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-muted);
}

.timeline__title {
  font-size: var(--gf-text-body);
  font-weight: var(--gf-weight-medium);
  color: var(--gf-color-ink);
}

.timeline__detail {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
  line-height: 1.5;
}

@media (max-width: 1279px) {
  .history__top {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 768px) {
  .summary__param-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .summary__facts {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .records__head {
    align-items: flex-start;
    flex-direction: column;
  }

  .records__tabs {
    width: 100%;
    overflow-x: auto;
  }
}

.ops__disruptions {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  margin-top: var(--gf-space-sm);
  padding-top: var(--gf-space-sm);
  border-top: var(--gf-border-width) solid var(--gf-color-hairline);
}

.ops__disruption-list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  list-style: none;
  padding: 0;
  margin: 0;
}

.ops__disruption {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: var(--gf-space-xs);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
}

.ops__disruption-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-xs);
  font-size: var(--gf-text-micro);
}

.ops__confirm {
  display: inline-flex;
  align-items: center;
  gap: var(--gf-space-xs);
  font-size: var(--gf-text-micro);
}
</style>
