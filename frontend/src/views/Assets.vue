<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'

import AppIcon from '@/components/AppIcon.vue'
import Drawer from '@/components/Drawer.vue'
import EvidenceUploader from '@/components/operations/EvidenceUploader.vue'
import { assetSrc } from '@/components/operations/evidence'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import PendingAction from '@/components/static/PendingAction.vue'
import TableRegion from '@/components/static/TableRegion.vue'
import ActionDialog from '@/components/review/ActionDialog.vue'
import { completeRepair, createAsset, getAsset, listAssets, retireDevice, toApiError } from '@/api'
import { useResource } from '@/composables/useResource'
import { useUiStore } from '@/stores/ui'
import type { AssetDetail, AssetView, CategoryCode, Evidence } from '@/types/entities'
import { CATEGORY_LABELS, PHYSICAL_STATUS_LABELS, PHYSICAL_STATUS_TONE } from '@/types/labels'

interface TypeNode {
  typeId: string
  name: string
  count: number
}

interface CategoryNode {
  code: CategoryCode
  label: string
  count: number
  types: TypeNode[]
}

type Selection = { kind: 'all' } | { kind: 'category'; code: CategoryCode } | { kind: 'type'; typeId: string }

interface ParamRow {
  key: string
  value: string
  /** Field not yet verified against the real device (ADR-09: never guess from the name). */
  unknown: boolean
}

const CATEGORY_ORDER: CategoryCode[] = ['CAM', 'LEN', 'LGT', 'AUD', 'SUP', 'BAT', 'DAT']

/* 资产状态命令（a3 #22）：维修回库 / 弃用。 */
const lifecycle = ref<'repair' | 'retire' | null>(null)
const lifecycleNote = ref('')
const lifecycleBusy = ref(false)
const lifecycleError = ref('')

function openLifecycle(kind: 'repair' | 'retire'): void {
  lifecycle.value = kind
  lifecycleNote.value = ''
  lifecycleError.value = ''
}

async function submitLifecycle(): Promise<void> {
  const asset = detail.value
  if (!asset || !lifecycle.value || lifecycleBusy.value) return
  if (!lifecycleNote.value.trim()) {
    lifecycleError.value = '请填写说明或原因'
    return
  }
  lifecycleBusy.value = true
  try {
    if (lifecycle.value === 'repair') {
      await completeRepair(asset.instance_id, lifecycleNote.value.trim())
    } else {
      await retireDevice(asset.instance_id, lifecycleNote.value.trim())
    }
    lifecycle.value = null
    await resource.load()
    if (activeCode.value) await openDetail(activeCode.value)
  } catch (caught) {
    lifecycleError.value = toApiError(caught).message
  } finally {
    lifecycleBusy.value = false
  }
}

const ui = useUiStore()
const resource = useResource(listAssets)

const view = computed(() => resource.data.value ?? [])
const forcedEmpty = computed(() => ui.mode === 'empty')
const isForbidden = computed(() => {
  const code = resource.error.value?.code
  return code === 'FORBIDDEN' || code === 'DEMO_FORBIDDEN'
})
const isEmpty = computed(
  () => forcedEmpty.value || (resource.data.value !== null && view.value.length === 0),
)

const awaiting = computed(() => resource.pending.value && resource.data.value === null)

const total = computed(() => view.value.length)
const typeCount = computed(() => {
  const ids: string[] = []
  for (const asset of view.value) if (!ids.includes(asset.type_id)) ids.push(asset.type_id)
  return ids.length
})

const categoryTree = computed<CategoryNode[]>(() =>
  CATEGORY_ORDER.map((code) => {
    const assets = view.value.filter((asset) => asset.category_code === code)
    const types: TypeNode[] = []
    for (const asset of assets) {
      const existing = types.find((node) => node.typeId === asset.type_id)
      if (existing) existing.count += 1
      else types.push({ typeId: asset.type_id, name: asset.type_name, count: 1 })
    }
    types.sort((a, b) => a.name.localeCompare(b.name))
    return { code, label: CATEGORY_LABELS[code], count: assets.length, types }
  }).filter((node) => node.count > 0),
)

const selection = ref<Selection>({ kind: 'all' })
const expanded = ref<CategoryCode[]>(CATEGORY_ORDER.slice())
const query = ref('')

function isExpanded(code: CategoryCode): boolean {
  return expanded.value.includes(code)
}

function toggle(code: CategoryCode): void {
  if (isExpanded(code)) expanded.value = expanded.value.filter((item) => item !== code)
  else expanded.value = expanded.value.concat([code])
}

function selectAll(): void {
  selection.value = { kind: 'all' }
}

function selectCategory(code: CategoryCode): void {
  selection.value = { kind: 'category', code }
  if (!isExpanded(code)) expanded.value = expanded.value.concat([code])
}

function selectType(typeId: string): void {
  selection.value = { kind: 'type', typeId }
}

function clearFilters(): void {
  query.value = ''
  selection.value = { kind: 'all' }
}

const scopeLabel = computed(() => {
  const current = selection.value
  if (current.kind === 'all') return '全部品类'
  if (current.kind === 'category') return CATEGORY_LABELS[current.code]
  const asset = view.value.find((item) => item.type_id === current.typeId)
  return asset ? asset.type_name : '指定型号'
})

const filtered = computed<AssetView[]>(() => {
  const needle = query.value.trim().toLowerCase()
  return view.value.filter((asset) => {
    if (selection.value.kind === 'category' && asset.category_code !== selection.value.code) {
      return false
    }
    if (selection.value.kind === 'type' && asset.type_id !== selection.value.typeId) return false
    if (!needle) return true
    const haystack = [
      asset.asset_code,
      asset.type_name,
      asset.storage_location,
      asset.serial_number,
      asset.condition,
      PHYSICAL_STATUS_LABELS[asset.physical_status],
    ]
      .join(' ')
      .toLowerCase()
    return haystack.includes(needle)
  })
})

const activeCode = ref<string | null>(null)
const detailFull = ref<AssetDetail | null>(null)
const detail = computed<AssetView | null>(() => {
  if (!activeCode.value) return null
  return view.value.find((asset) => asset.asset_code === activeCode.value) ?? null
})
/** Stored archive photos (baseline purpose) shown in the detail drawer. */
const detailPhotos = computed(() =>
  (detailFull.value?.evidence ?? []).filter((item) => item.purpose === 'baseline'),
)
const detailOpen = computed({
  get: () => activeCode.value !== null,
  set: (value: boolean) => {
    if (!value) activeCode.value = null
  },
})
const detailTitle = computed(() => activeCode.value ?? '设备详情')
const detailDesc = computed(() => {
  const asset = detail.value
  if (!asset) return ''
  return asset.type_name + ' · ' + CATEGORY_LABELS[asset.category_code] + ' · SN ' + asset.serial_number
})
/** 各类别的应有参数（SRS §5.6.1 / 05 §A.4）：缺失时要显式标「未知」，不能直接不显示。 */
const PARAM_SCHEMA: Record<CategoryCode, string[]> = {
  CAM: ['分辨率', '传感器', '镜头卡口', '电池型号'],
  LEN: ['焦距', '最大光圈', '镜头卡口', '变焦'],
  LGT: ['功率', '色温', '供电方式'],
  AUD: ['通道', '传输', '供电'],
  SUP: ['最大承重', '最高高度', '云台', '自重'],
  BAT: ['容量', '电压', '接口'],
  DAT: ['容量', '速度等级', '接口'],
}
const detailParams = computed<ParamRow[]>(() => {
  const attrs = detail.value?.fixed_category_attributes ?? {}
  const category = detail.value?.category_code
  const expected = category ? (PARAM_SCHEMA[category] ?? []) : []
  const keys = [...expected, ...Object.keys(attrs).filter((key) => !expected.includes(key))]
  return keys.map((key) => {
    const raw = attrs[key]
    const text = raw === null || raw === undefined ? '' : String(raw).trim()
    return { key, value: text || '未知', unknown: text.length === 0 }
  })
})
const hasUnknownParam = computed(() => detailParams.value.some((param) => param.unknown))
/** Valid reservations would be silently stranded by 弃用 (SDD 表 4-5). */
const pendingReservations = computed(
  () => (detailFull.value?.reservations ?? []).filter((item) => item.reservation_status === 'valid').length,
)

async function openDetail(code: string): Promise<void> {
  activeCode.value = code
  detailFull.value = null
  try {
    detailFull.value = await getAsset(code)
  } catch {
    detailFull.value = null
  }
}

const createOpen = ref(false)
const formCode = ref('')
const formType = ref('')
const formStorage = ref('')
const formCondition = ref('')
const formSerial = ref('')
const formNote = ref('')
const formEvidence = ref<Evidence[]>([])
const submitting = ref(false)
const submitError = ref('')

const canSubmit = computed(
  () =>
    formCode.value.trim() !== '' &&
    formType.value !== '' &&
    formStorage.value.trim() !== '' &&
    formEvidence.value.length > 0 &&
    !submitting.value,
)

/** Only the first blocked requirement, phrased as the next thing to do. */
const submitHint = computed(() => {
  if (formCode.value.trim() === '') return '请先填写资产编号。'
  if (formType.value === '') return '请先选择型号。'
  if (formStorage.value.trim() === '') return '请先填写储位。'
  if (formEvidence.value.length === 0) return '至少上传一张外观特写才能添加。'
  return ''
})

function openCreate(): void {
  createOpen.value = true
  formCode.value = ''
  formType.value = ''
  formStorage.value = ''
  formCondition.value = ''
  formSerial.value = ''
  formNote.value = ''
  formEvidence.value = []
  submitError.value = ''
  submitting.value = false
}

async function submitCreate(): Promise<void> {
  if (submitting.value) return
  submitError.value = ''
  if (!canSubmit.value) {
    submitError.value = submitHint.value
    return
  }
  submitting.value = true
  try {
    const created = await createAsset({
      asset_code: formCode.value,
      type_id: formType.value,
      storage_location: formStorage.value,
      condition: formCondition.value,
      serial_number: formSerial.value,
      note: formNote.value,
      evidence_id: formEvidence.value[0]?.evidence_id ?? null,
    })
    createOpen.value = false
    await resource.load()
    activeCode.value = created.asset_code
  } catch (caught) {
    submitError.value = toApiError(caught).message
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="gf-page assets" :data-ready="resource.ready.value ? 'true' : 'false'" data-screen="P2">
    <header class="assets__head">
      <div class="assets__titles">
        <h1 class="gf-display">资产台账与储位管理</h1>
        <p class="assets__sub">
          在册 <span class="gf-num">{{ resource.data.value ? total : '—' }}</span> 台设备 ·
          <span class="gf-num">{{ resource.data.value ? typeCount : '—' }}</span> 个型号
        </p>
      </div>
      <div class="assets__actions">
        <label class="assets__search">
          <AppIcon name="search" :size="14" class="assets__search-icon" />
          <span class="gf-visually-hidden">搜索设备</span>
          <input
            v-model="query"
            class="gf-input assets__search-input"
            type="search"
            placeholder="搜索编号 / 型号 / 储位 / SN"
            spellcheck="false"
          />
        </label>
        <button type="button" class="gf-btn gf-btn--primary assets__create" @click="openCreate">
          <AppIcon name="plus" :size="14" />
          添加新设备
        </button>
      </div>
    </header>

    <StatePanel v-if="resource.skeleton.value" variant="loading" :rows="7" />

    <div v-else-if="awaiting" class="page-pending" aria-hidden="true" />

    <StatePanel
      v-else-if="isForbidden"
      variant="forbidden"
      reason="资产台账只对设备库管理员开放；系统管理员不继承库管权限。"
      next="需要设备库管理员权限；请联系系统管理员调整角色后再查看。"
      :show-retry="false"
    />

    <StatePanel
      v-else-if="resource.error.value"
      variant="error"
      :reason="resource.error.value.message"
      next="重试一次；若仍失败，请联系系统管理员检查数据服务。"
      @retry="resource.retry()"
    />

    <StatePanel
      v-else-if="isEmpty"
      variant="empty"
      title="还没有设备，先添加一台"
      reason="台账里还没有任何设备记录。"
      next="填写编号、型号与储位，并上传一张外观特写即可添加。"
      retry-label="添加新设备"
      action-icon="plus"
      @retry="openCreate"
    />

    <template v-else>
      <div class="assets__body">
        <aside class="assets__tree" aria-labelledby="assets-tree-title">
          <header class="tree__head">
            <h2 id="assets-tree-title" class="gf-section-title">品类</h2>
            <span class="tree__total gf-num">{{ total }} 台</span>
          </header>

          <ul class="tree__list">
            <li>
              <button
                type="button"
                class="tree__node tree__node--root"
                :class="{ 'is-active': selection.kind === 'all' }"
                :aria-pressed="selection.kind === 'all'"
                @click="selectAll"
              >
                <span class="tree__label">全部设备</span>
                <span class="tree__num gf-num">{{ total }}</span>
              </button>
            </li>
            <li v-for="node in categoryTree" :key="node.code">
              <div
                class="tree__row"
                :class="{ 'is-active': selection.kind === 'category' && selection.code === node.code }"
              >
                <button
                  type="button"
                  class="tree__twist"
                  :aria-expanded="isExpanded(node.code)"
                  :aria-label="node.label + ' 展开或收起型号'"
                  @click="toggle(node.code)"
                >
                  <AppIcon
                    :name="isExpanded(node.code) ? 'chevron-down' : 'chevron-right'"
                    :size="14"
                  />
                </button>
                <button
                  type="button"
                  class="tree__node"
                  :aria-pressed="selection.kind === 'category' && selection.code === node.code"
                  @click="selectCategory(node.code)"
                >
                  <span class="tree__label">{{ node.label }}</span>
                  <span class="tree__num gf-num">{{ node.count }}</span>
                </button>
              </div>
              <ul v-if="isExpanded(node.code)" class="tree__children">
                <li v-for="type in node.types" :key="type.typeId">
                  <button
                    type="button"
                    class="tree__node tree__node--child"
                    :class="{ 'is-active': selection.kind === 'type' && selection.typeId === type.typeId }"
                    :aria-pressed="selection.kind === 'type' && selection.typeId === type.typeId"
                    @click="selectType(type.typeId)"
                  >
                    <span class="tree__label">{{ type.name }}</span>
                    <span class="tree__num gf-num">{{ type.count }}</span>
                  </button>
                </li>
              </ul>
            </li>
          </ul>
        </aside>

        <section class="assets__main" aria-labelledby="assets-table-title">
          <header class="assets__main-head">
            <div class="assets__main-titles">
              <h2 id="assets-table-title" class="gf-section-title">设备台账</h2>
              <p class="assets__main-meta">
                {{ scopeLabel }} · 显示
                <span class="gf-num">{{ filtered.length }}</span> 台
              </p>
            </div>
            <button
              v-if="query.trim() !== '' || selection.kind !== 'all'"
              type="button"
              class="gf-btn gf-btn--sm"
              @click="clearFilters"
            >
              <AppIcon name="reset" :size="14" />
              清除筛选
            </button>
          </header>

          <StatePanel
            v-if="filtered.length === 0"
            variant="empty"
            compact
            title="没有匹配的设备，试试放宽条件"
            :reason="'当前搜索词或品类筛选把 ' + total + ' 台设备全部排除了。'"
            next="清空搜索框，或把左侧品类切回「全部设备」。"
            retry-label="清除筛选"
            @retry="clearFilters"
          />

          <TableRegion v-else label="设备台账">
            <table class="gf-table assets__table">
              <colgroup>
                <col style="width: 128px" />
                <col style="width: 200px" />
                <col style="width: 96px" />
                <col style="width: 200px" />
                <col style="width: 96px" />
                <col style="width: 120px" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">编号</th>
                  <th scope="col">型号</th>
                  <th scope="col">状态</th>
                  <th scope="col">储位</th>
                  <th scope="col">成色</th>
                  <th scope="col" class="assets__th-ops">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="asset in filtered" :key="asset.asset_code">
                  <td>
                    <button type="button" class="assets__code" @click="openDetail(asset.asset_code)">
                      {{ asset.asset_code }}
                    </button>
                  </td>
                  <td class="assets__model" :title="asset.type_name">{{ asset.type_name }}</td>
                  <td>
                    <StatusBadge
                      :tone="PHYSICAL_STATUS_TONE[asset.physical_status]"
                      :label="PHYSICAL_STATUS_LABELS[asset.physical_status]"
                      dot
                      size="sm"
                    />
                  </td>
                  <td class="assets__location" :title="asset.storage_location">
                    {{ asset.storage_location }}
                  </td>
                  <td>{{ asset.condition }}</td>
                  <td class="assets__ops">
                    <button
                      type="button"
                      class="gf-btn gf-btn--sm"
                      @click="openDetail(asset.asset_code)"
                    >
                      查看详情
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </TableRegion>
        </section>
      </div>

      <section class="consumable" aria-labelledby="assets-consumable-title">
        <div class="consumable__text">
          <h2 id="assets-consumable-title" class="gf-section-title">耗材</h2>
          <p>
            耗材暂不纳入台账管理；需要领用时请联系设备库管理员线下登记。
          </p>
        </div>
      </section>
    </template>

    <Drawer
      v-model="detailOpen"
      :title="detailTitle"
      :description="detailDesc"
      width="540px"
    >
      <div v-if="detail" class="detail">
        <div class="detail__status">
          <StatusBadge
            :tone="PHYSICAL_STATUS_TONE[detail.physical_status]"
            :label="PHYSICAL_STATUS_LABELS[detail.physical_status]"
            dot
          />
          <span class="detail__location">{{ detail.storage_location }}</span>
          <span class="detail__condition">成色 {{ detail.condition }}</span>
        </div>

        <section class="detail__section" aria-labelledby="detail-params-title">
          <h3 id="detail-params-title" class="detail__title">型号参数</h3>
          <dl class="params">
            <div v-for="param in detailParams" :key="param.key" class="params__row">
              <dt>{{ param.key }}</dt>
              <dd :class="{ 'params__unknown': param.unknown }">{{ param.value }}</dd>
            </div>
          </dl>
          <p v-if="hasUnknownParam" class="gf-hint params__note">
            标「未知」的字段尚未核对，不参与兼容性判断；核对后由库管补录。
          </p>
        </section>

        <section class="detail__section" aria-labelledby="detail-photo-title">
          <h3 id="detail-photo-title" class="detail__title">外观特写</h3>
          <ul v-if="detailPhotos.length" class="detail__photos">
            <li v-for="item in detailPhotos" :key="item.evidence_id" class="detail__photo">
              <img :src="assetSrc(item.object_reference)" alt="外观特写" loading="lazy" />
            </li>
          </ul>
          <p v-else class="detail__empty">暂无外观特写。</p>
        </section>

        <section class="detail__section" aria-labelledby="detail-instance-title">
          <h3 id="detail-instance-title" class="detail__title">单机信息</h3>
          <dl class="params">
            <div class="params__row">
              <dt>资产编号</dt>
              <dd class="gf-mono">{{ detail.asset_code }}</dd>
            </div>
            <div class="params__row">
              <dt>出厂序列号</dt>
              <dd class="gf-mono">{{ detail.serial_number }}</dd>
            </div>
            <div class="params__row">
              <dt>入库日期</dt>
              <dd class="gf-mono">{{ detail.commissioned_at }}</dd>
            </div>
            <div class="params__row">
              <dt>备注</dt>
              <dd>{{ detail.note || '—' }}</dd>
            </div>
          </dl>
        </section>

        <section class="detail__section" aria-labelledby="detail-actions-title">
          <h3 id="detail-actions-title" class="detail__title">状态登记</h3>
          <div class="detail__actions">
            <button
              v-if="detail.physical_status === 'under_repair'"
              type="button"
              class="gf-btn gf-btn--sm"
              @click="openLifecycle('repair')"
            >
              维修完成
            </button>
            <button
              v-if="
                detail.physical_status === 'under_repair' ||
                detail.physical_status === 'available'
              "
              type="button"
              class="gf-btn gf-btn--sm gf-btn--danger"
              @click="openLifecycle('retire')"
            >
              弃用
            </button>
            <PendingAction
              label="外观特写维护"
              reason="需线下归档"
              next="外观照片由设备库管理员在库房归档。"
            />
          </div>
          <p v-if="detailFull?.accessories.length" class="detail__accessories">
            <span class="gf-label">随附配件</span>
            <span
              v-for="item in detailFull?.accessories ?? []"
              :key="item.accessory_id"
              class="detail__acc"
            >
              {{ item.name }} ×{{ item.expected_qty }}{{ item.unit }}
            </span>
          </p>
        </section>
      </div>

      <template #footer>
        <RouterLink
          v-if="detail"
          class="gf-btn gf-btn--sm"
          :to="'/admin/assets/' + detail.asset_code"
        >
          查看完整履历
          <AppIcon name="arrow-right" :size="14" />
        </RouterLink>
        <button type="button" class="gf-btn gf-btn--sm" @click="detailOpen = false">关闭</button>
      </template>
    </Drawer>

    <Drawer
      v-model="createOpen"
      title="添加新设备"
      description="填写编号、型号与储位，上传外观特写后确认添加。"
      width="540px"
    >
      <form id="create-form" class="create" novalidate @submit.prevent="submitCreate">
        <div class="gf-field">
          <label class="gf-label" for="create-code">资产编号</label>
          <input
            id="create-code"
            v-model="formCode"
            class="gf-input"
            type="text"
            placeholder="例如 CAM-0004"
            autocomplete="off"
            spellcheck="false"
          />
        </div>

        <div class="gf-field">
          <label class="gf-label" for="create-type">型号</label>
          <select id="create-type" v-model="formType" class="gf-select">
            <option value="">请选择型号</option>
            <template v-for="node in categoryTree" :key="node.code">
              <option v-for="type in node.types" :key="type.typeId" :value="type.typeId">
                {{ node.label }} · {{ type.name }}
              </option>
            </template>
          </select>
        </div>

        <div class="create__grid">
          <div class="gf-field">
            <label class="gf-label" for="create-storage">储位</label>
            <input
              id="create-storage"
              v-model="formStorage"
              class="gf-input"
              type="text"
              placeholder="例如 A 柜-第 2 层-05 号格"
            />
          </div>
          <div class="gf-field">
            <label class="gf-label" for="create-condition">成色</label>
            <input
              id="create-condition"
              v-model="formCondition"
              class="gf-input"
              type="text"
              placeholder="例如 九成新"
            />
          </div>
        </div>

        <div class="gf-field">
          <label class="gf-label" for="create-serial">出厂序列号</label>
          <input
            id="create-serial"
            v-model="formSerial"
            class="gf-input"
            type="text"
            placeholder="例如 SN-88421007"
            autocomplete="off"
            spellcheck="false"
          />
        </div>

        <div class="gf-field">
          <label class="gf-label" for="create-note">备注</label>
          <textarea
            id="create-note"
            v-model="formNote"
            class="gf-textarea"
            placeholder="外观瑕疵、随附配件等"
          />
        </div>

        <div class="gf-field">
          <span class="gf-label">外观特写</span>
          <EvidenceUploader
            v-model="formEvidence"
            purpose="baseline"
            label="外观特写"
            hint="至少上传一张外观特写。"
            :max="1"
          />
        </div>

        <p v-if="submitError" class="create__error" role="alert">
          <AppIcon name="alert" :size="14" />
          <span>{{ submitError }}</span>
        </p>
      </form>

      <template #footer>
        <button type="button" class="gf-btn gf-btn--sm" @click="createOpen = false">关闭</button>
        <div class="create__foot">
          <p v-if="submitHint && !submitError" class="create__reason-line">{{ submitHint }}</p>
          <button type="submit" form="create-form" class="gf-btn gf-btn--primary" :disabled="!canSubmit">
            {{ submitting ? '保存中…' : '确认添加' }}
          </button>
        </div>
      </template>
    </Drawer>

    <ActionDialog
      :model-value="lifecycle !== null"
      :title="lifecycle === 'repair' ? '登记维修完成' : '确认弃用设备'"
      :description="detail ? `${detail.asset_code} · ${detail.type_name}` : ''"
      :confirm-label="lifecycle === 'repair' ? '确认维修完成' : '确认弃用'"
      :tone="lifecycle === 'repair' ? 'primary' : 'danger'"
      :busy="lifecycleBusy"
      @update:model-value="lifecycle = null"
      @confirm="submitLifecycle"
    >
      <p class="gf-hint">
        <template v-if="lifecycle === 'repair'">
          确认实物已回库、可正常使用后，设备转「可使用」。
        </template>
        <template v-else-if="detail?.physical_status === 'available'">
          该设备仍可使用，确认弃用？弃用后编号保留、历史不可改，且不可撤销。
        </template>
        <template v-else>
          确认不可修复或决定报废后，设备转「已弃用」，编号保留、历史不可改。
        </template>
      </p>
      <p v-if="lifecycle === 'retire' && pendingReservations > 0" class="gf-hint lifecycle__warn">
        该设备还有 {{ pendingReservations }} 笔尚未出库的预约。弃用不会删除它们，但这些明细到出库时会被设备状态拦下，需要另行协调换机或取消。
      </p>
      <div class="gf-field">
        <label class="gf-label" for="p2-lifecycle-note">
          {{ lifecycle === 'repair' ? '维修说明' : '弃用原因' }}（必填）
        </label>
        <textarea
          id="p2-lifecycle-note"
          v-model="lifecycleNote"
          class="gf-textarea"
          rows="3"
          placeholder="例如：更换 HDMI 接口后功能正常 / 主板烧毁无法修复"
        />
      </div>
      <p v-if="lifecycleError" class="gf-invalid" role="alert">{{ lifecycleError }}</p>
    </ActionDialog>
  </div>
</template>

<style scoped>
.detail__accessories {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gf-space-sm);
  margin-top: var(--gf-space-sm);
}

.detail__acc {
  padding: 1px 6px;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-xs);
  background-color: var(--gf-color-surface-soft);
  font-size: var(--gf-text-badge);
}

.assets {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
}

.page-pending {
  min-height: 260px;
}

.assets__head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--gf-space-lg);
  flex-wrap: wrap;
}

.assets__titles {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  min-width: 0;
}

.assets__sub {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.assets__sub .gf-num {
  color: var(--gf-color-ink);
}

.assets__actions {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
}

.assets__search {
  position: relative;
  display: inline-flex;
  align-items: center;
}

.assets__search-icon {
  position: absolute;
  left: var(--gf-space-sm);
  color: var(--gf-color-ink-muted);
  pointer-events: none;
}

.assets__search-input {
  width: 260px;
  padding-left: var(--gf-space-xl);
}

.assets__body {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  gap: var(--gf-space-lg);
  align-items: start;
}

/* ---------- Category tree ---------- */

.assets__tree {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-md);
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  box-shadow: var(--gf-shadow-card);
}

.tree__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  padding-bottom: var(--gf-space-sm);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.tree__total {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.tree__list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
}

.tree__row {
  display: flex;
  align-items: center;
  gap: var(--gf-space-xs);
  border-radius: var(--gf-radius-sm);
}

.tree__row.is-active {
  background-color: var(--gf-color-primary-subtle);
}

.tree__row.is-active .tree__node {
  color: var(--gf-color-primary-ink);
  font-weight: var(--gf-weight-medium);
}

.tree__twist {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--gf-space-xl);
  height: var(--gf-control-height-sm);
  padding: 0;
  border: 0;
  border-radius: var(--gf-radius-xs);
  background: none;
  color: var(--gf-color-ink-secondary);
}

.tree__twist:hover {
  background-color: var(--gf-color-surface-soft);
  color: var(--gf-color-ink);
}

.tree__node {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  flex: 1 1 auto;
  min-width: 0;
  min-height: var(--gf-control-height-sm);
  padding: 0 var(--gf-space-sm);
  border: 0;
  border-radius: var(--gf-radius-sm);
  background: none;
  color: var(--gf-color-ink);
  font-size: var(--gf-text-micro);
  text-align: left;
}

.tree__node:hover {
  background-color: var(--gf-color-surface-soft);
}

.tree__node.is-active {
  background-color: var(--gf-color-primary-subtle);
  color: var(--gf-color-primary-ink);
  font-weight: var(--gf-weight-medium);
}

.tree__node--root {
  width: 100%;
  font-weight: var(--gf-weight-medium);
}

.tree__node--child {
  padding-left: var(--gf-space-xl);
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-badge);
}

.tree__node--child.is-active {
  color: var(--gf-color-primary-ink);
}

.tree__label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tree__num {
  color: var(--gf-color-ink-muted);
  font-size: var(--gf-text-badge);
}

.tree__children {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding-bottom: var(--gf-space-xs);
}

/* ---------- Asset table ---------- */

.assets__main {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
  min-width: 0;
}

.assets__main-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--gf-space-md);
}

.assets__main-titles {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.assets__main-meta {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.assets__main-meta .gf-num {
  color: var(--gf-color-ink);
}

.assets__table {
  table-layout: fixed;
  min-width: 840px;
}

.assets__model {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.assets__code {
  padding: 0;
  border: 0;
  background: none;
  color: var(--gf-color-ink);
  font-family: var(--gf-font-mono);
  font-size: var(--gf-text-code);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  text-decoration: underline;
  text-decoration-color: var(--gf-color-hairline-strong);
  text-underline-offset: 0.24em;
}

.assets__code:hover {
  color: var(--gf-color-primary-ink);
  text-decoration-color: currentColor;
}

.assets__location {
  overflow: hidden;
  color: var(--gf-color-ink-secondary);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.assets__th-ops {
  text-align: center;
  white-space: nowrap;
}

.assets__ops {
  text-align: right;
  white-space: nowrap;
}

/* ---------- Consumable placeholder ---------- */

.consumable {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gf-space-lg);
  padding: var(--gf-space-lg);
  border: var(--gf-border-width) dashed var(--gf-color-hairline-strong);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface-soft);
}

.consumable__text {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-xs);
  max-width: 68ch;
}

.consumable__text p {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

/* ---------- Detail drawer ---------- */

.detail {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
}

.detail__status {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  flex-wrap: wrap;
  padding-bottom: var(--gf-space-md);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.detail__location {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
}

.detail__condition {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.detail__section {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.detail__title {
  font-size: var(--gf-text-badge);
  font-weight: var(--gf-weight-semibold);
  letter-spacing: var(--gf-tracking-badge);
  color: var(--gf-color-ink-secondary);
}

.params {
  display: flex;
  flex-direction: column;
  margin: 0;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  overflow: hidden;
}

.params__row {
  display: grid;
  grid-template-columns: 96px minmax(0, 1fr);
  gap: var(--gf-space-md);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.params__row:last-child {
  border-bottom: 0;
}

.params__unknown {
  color: var(--gf-color-ink-muted);
}

.params__note {
  margin-top: var(--gf-space-sm);
}

.lifecycle__warn {
  margin-top: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-left: 3px solid var(--gf-color-warning);
  border-radius: var(--gf-radius-xs);
  background: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
}

.params__row dt {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.params__row dd {
  margin: 0;
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink);
  overflow-wrap: anywhere;
}

.detail__photos {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: var(--gf-space-sm);
}

.detail__photo {
  aspect-ratio: 4 / 3;
  overflow: hidden;
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-surface-soft);
}

.detail__photo img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.detail__empty {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.detail__actions {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-md);
}

/* ---------- Create form ---------- */

.create {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
}

.create__grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: var(--gf-space-md);
}

.create__foot {
  display: flex;
  align-items: center;
  gap: var(--gf-space-md);
  margin-left: auto;
}

.create__reason-line {
  font-size: var(--gf-text-badge);
  color: var(--gf-color-ink-secondary);
}

.create__error {
  display: flex;
  align-items: center;
  gap: var(--gf-space-sm);
  padding: var(--gf-space-sm) var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-danger-bg);
  color: var(--gf-color-danger);
  font-size: var(--gf-text-micro);
}

@media (max-width: 1023px) {
  .assets__body {
    grid-template-columns: minmax(0, 1fr);
  }

  .tree__list {
    flex-direction: row;
    flex-wrap: wrap;
    gap: var(--gf-space-xs);
  }

  .tree__children {
    display: none;
  }

  .tree__row.is-active {
  background-color: var(--gf-color-primary-subtle);
}

.tree__row.is-active .tree__node {
  color: var(--gf-color-primary-ink);
  font-weight: var(--gf-weight-medium);
}

.tree__twist {
    display: none;
  }

  .tree__node--root {
    width: auto;
  }

  .assets__create {
    display: none;
  }
}

@media (max-width: 768px) {
  .assets__search-input {
    width: 100%;
  }

  .assets__actions {
    width: 100%;
  }

  .assets__search {
    flex: 1 1 auto;
  }

  .consumable {
    flex-direction: column;
  }

  .create__grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
