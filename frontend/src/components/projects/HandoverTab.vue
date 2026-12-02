<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
import StatePanel from '@/components/StatePanel.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import type { Tone } from '@/types/labels'
import { formatDateTime } from '@/utils/format'

interface HandoverRow {
  id: string
  kind: string
  occurredAt: string
  operator: string
  evidence: string
  result: string
  resultTone: Tone
  damage: string
  damageTone: Tone
  assetCode: string
}

defineProps<{ rows: HandoverRow[] }>()

const emit = defineEmits<{ (event: 'view', recordId: string): void }>()
</script>

<template>
  <StatePanel
    v-if="rows.length === 0"
    variant="empty"
    compact
    title="本项目还没有交接记录"
    reason="出库与接收点验完成后，会在这里留下操作人、时间与证据。"
    next="设备库管理员在交接台完成出库或接收后，回本页查看。"
    :show-retry="false"
  />

  <div v-else class="gf-table-wrap" role="region" tabindex="0" aria-label="项目交接与验收记录">
    <table class="gf-table handover">
      <colgroup>
        <col style="width: 112px" />
        <col style="width: 84px" />
        <col style="width: 148px" />
        <col style="width: 84px" />
        <col />
        <col style="width: 120px" />
        <col style="width: 92px" />
      </colgroup>
      <thead>
        <tr>
          <th scope="col">资产编号</th>
          <th scope="col">交接类型</th>
          <th scope="col">时间</th>
          <th scope="col">操作人</th>
          <th scope="col" class="col-evidence">证据</th>
          <th scope="col">验收结论</th>
          <th scope="col">操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="row.id">
          <td><span class="gf-code-chip">{{ row.assetCode }}</span></td>
          <td>{{ row.kind }}</td>
          <td><span class="gf-num">{{ formatDateTime(row.occurredAt) }}</span></td>
          <td>{{ row.operator }}</td>
          <td class="col-evidence" :title="row.evidence">{{ row.evidence }}</td>
          <td>
            <StatusBadge
              v-if="row.result !== '—'"
              :tone="row.damage !== '—' ? row.damageTone : row.resultTone"
              :label="row.damage !== '—' ? `${row.result} · ${row.damage}` : row.result"
              size="sm"
            />
            <span v-else class="gf-muted">—</span>
          </td>
          <td>
            <button type="button" class="gf-btn gf-btn--sm" @click="emit('view', row.id)">
              <AppIcon name="eye" :size="14" />
              查看
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.handover {
  table-layout: fixed;
}

/* Fixed columns must not wrap; only the evidence cell may take a second line. */
.handover th,
.handover td {
  white-space: nowrap;
}

.handover td.col-evidence {
  overflow: hidden;
  text-overflow: ellipsis;
}

@media (max-width: 1279px) {
  .col-evidence {
    display: none;
  }
}

@media (max-width: 768px) {
  .col-evidence {
    display: none;
  }
}
</style>
