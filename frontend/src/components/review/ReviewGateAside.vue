<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import GatePanel from '@/components/GatePanel.vue'
import type { Batch, BorrowLineView } from '@/types/entities'
import { PHYSICAL_STATUS_LABELS } from '@/types/labels'

/** P3 right-hand gate diagnostics: checklist + batch composition + per-instance root causes. */
const props = defineProps<{
  batch: Batch | null
  avoidance: boolean
  projectCode: string
  projectId: string
}>()

const pendingConfirm = computed<BorrowLineView[]>(
  () =>
    props.batch?.lines.filter(
      (line) => line.lead_confirmation === 'pending' || line.lead_confirmation === 'rejected',
    ) ?? [],
)

const blocked = computed<BorrowLineView[]>(
  () =>
    props.batch?.lines.filter(
      (line) => line.conflicts.length > 0 || line.asset.physical_status !== 'available',
    ) ?? [],
)

const unreviewed = computed<BorrowLineView[]>(
  () => props.batch?.lines.filter((line) => line.review_result !== 'passed') ?? [],
)

function blockReason(line: BorrowLineView): string {
  const conflict = line.conflicts[0]
  if (conflict) {
    return `与 ${conflict.project_name} ${conflict.start_date}→${conflict.end_date} 档期重叠`
  }
  return `当前为${PHYSICAL_STATUS_LABELS[line.asset.physical_status]}，暂不可借用`
}

const hint = '三条门禁与清单版本一致后才可批准；批量核查只记录核查结果，不跳过任何门禁。'
</script>

<template>
  <aside class="gate-aside" aria-label="门禁诊断与批次构成">
    <GatePanel
      v-if="batch"
      :title="`门禁诊断 · ${batch.request.request_id}`"
      :items="batch.gate.items"
      :hint="hint"
    />

    <section v-else class="gate-aside__card gate-aside__card--calm" aria-labelledby="gate-none-title">
      <h2 id="gate-none-title" class="gate-aside__title">当前无待审批次</h2>
      <p class="gate-aside__text">
        本页转为只读设备总览：可以查看全部批次、明细状态与核查结果，并可对「已批准 / 执行中」批次里未出库的明细执行「取消预约」。
      </p>
      <p class="gate-aside__text">
        下一步：到项目工作台查看申请进度；负责人提交新的追加申请后，待审批分组会重新置顶。
      </p>
      <RouterLink
        v-if="projectId"
        class="gf-btn gf-btn--sm gate-aside__link"
        :to="{ path: '/projects', query: { id: projectId } }"
      >
        去项目工作台
      </RouterLink>
    </section>

    <section v-if="batch" class="gate-aside__card" aria-labelledby="gate-facts-title">
      <h2 id="gate-facts-title" class="gate-aside__title">本批构成</h2>
      <dl class="gate-aside__facts">
        <div class="gate-aside__fact">
          <dt>明细</dt>
          <dd class="gf-num">{{ batch.lines.length }} 件</dd>
        </div>
        <div class="gate-aside__fact">
          <dt>核查通过</dt>
          <dd class="gf-num">{{ batch.review_done }} / {{ batch.review_total }}</dd>
        </div>
        <div class="gate-aside__fact">
          <dt>待负责人确认</dt>
          <dd class="gf-num">{{ pendingConfirm.length }}</dd>
        </div>
        <div class="gate-aside__fact">
          <dt>冲突 / 不可用</dt>
          <dd class="gf-num">{{ blocked.length }}</dd>
        </div>
        <div class="gate-aside__fact">
          <dt>清单版本</dt>
          <dd class="gf-mono">v{{ batch.request.version }}</dd>
        </div>
      </dl>
    </section>

    <section v-if="batch" class="gate-aside__card" aria-labelledby="gate-blocks-title">
      <h2 id="gate-blocks-title" class="gate-aside__title">阻断与待确认</h2>

      <p v-if="unreviewed.length === 0 && pendingConfirm.length === 0 && blocked.length === 0" class="gate-aside__text">
        本批没有阻断项：全部明细核查通过、无需负责人确认、实例可使用且档期不重叠。
      </p>

      <div v-if="unreviewed.length > 0" class="gate-aside__group">
        <p class="gate-aside__group-title">未完成核查 {{ unreviewed.length }} 件</p>
        <ul class="gate-aside__list">
          <li v-for="line in unreviewed" :key="line.line_id" class="gate-aside__item">
            <span class="gf-code-chip">{{ line.asset.asset_code }}</span>
            <span class="gate-aside__reason">{{ line.asset.type_name }}</span>
          </li>
        </ul>
      </div>

      <div v-if="pendingConfirm.length > 0" class="gate-aside__group">
        <p class="gate-aside__group-title">等待负责人确认 {{ pendingConfirm.length }} 件</p>
        <ul class="gate-aside__list">
          <li v-for="line in pendingConfirm" :key="line.line_id" class="gate-aside__item">
            <span class="gf-code-chip">{{ line.asset.asset_code }}</span>
            <span class="gate-aside__reason">接受或拒绝后回到「待核查」，需重新核查</span>
          </li>
        </ul>
      </div>

      <div v-if="blocked.length > 0" class="gate-aside__group">
        <p class="gate-aside__group-title">冲突 / 不可用 {{ blocked.length }} 件</p>
        <ul class="gate-aside__list">
          <li v-for="line in blocked" :key="line.line_id" class="gate-aside__item">
            <span class="gf-code-chip">{{ line.asset.asset_code }}</span>
            <span class="gate-aside__reason">{{ blockReason(line) }}</span>
          </li>
        </ul>
      </div>
    </section>

    <p v-if="avoidance" class="gate-aside__note" role="note">
      <strong>审批人回避</strong>
      你是 {{ projectCode }} 的设备负责人，本批的批准与驳回由其他设备库管理员终审；逐件核查与调配仍可进行。
    </p>
  </aside>
</template>

<style scoped>
.gate-aside {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-lg);
  min-width: 0;
}

.gate-aside__card {
  border: var(--gf-border-width) solid var(--gf-color-hairline);
  border-radius: var(--gf-radius-md);
  background-color: var(--gf-color-surface);
  padding: var(--gf-space-lg);
}

.gate-aside__card--calm {
  border-color: var(--gf-color-hairline-strong);
}

.gate-aside__title {
  font-size: var(--gf-text-title);
  line-height: var(--gf-leading-title);
  letter-spacing: var(--gf-tracking-title);
  margin-bottom: var(--gf-space-md);
}

.gate-aside__text {
  color: var(--gf-color-ink-secondary);
}

.gate-aside__text + .gate-aside__text {
  margin-top: var(--gf-space-sm);
}

.gate-aside__link {
  margin-top: var(--gf-space-md);
}

.gate-aside__facts {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.gate-aside__fact {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--gf-space-sm);
  padding-bottom: var(--gf-space-xs);
  border-bottom: var(--gf-border-width) solid var(--gf-color-hairline);
}

.gate-aside__fact:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.gate-aside__fact dt {
  color: var(--gf-color-ink-secondary);
  font-size: var(--gf-text-micro);
}

.gate-aside__fact dd {
  margin: 0;
  color: var(--gf-color-ink);
  font-weight: var(--gf-weight-medium);
}

.gate-aside__group + .gate-aside__group {
  margin-top: var(--gf-space-md);
}

.gate-aside__group-title {
  font-size: var(--gf-text-micro);
  font-weight: var(--gf-weight-semibold);
  color: var(--gf-color-ink-secondary);
  margin-bottom: var(--gf-space-sm);
}

.gate-aside__list {
  display: flex;
  flex-direction: column;
  gap: var(--gf-space-sm);
}

.gate-aside__item {
  display: flex;
  align-items: flex-start;
  gap: var(--gf-space-sm);
}

.gate-aside__reason {
  font-size: var(--gf-text-micro);
  color: var(--gf-color-ink-secondary);
}

.gate-aside__note {
  padding: var(--gf-space-md);
  border-radius: var(--gf-radius-sm);
  background-color: var(--gf-color-warning-bg);
  color: var(--gf-color-warning-ink);
  font-size: var(--gf-text-micro);
  line-height: 1.5;
}

.gate-aside__note strong {
  display: block;
  margin-bottom: 2px;
}
</style>
