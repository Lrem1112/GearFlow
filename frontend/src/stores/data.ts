import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import seedJson from '../mock/seed.json'
import type { SeedData } from '../mock/types'

function cloneSeed(): SeedData {
  const parsed = JSON.parse(JSON.stringify(seedJson)) as SeedData
  if (!parsed.reservation_disruptions) parsed.reservation_disruptions = []
  if (!parsed.emergency_swaps) parsed.emergency_swaps = []
  return parsed
}

/**
 * Business data for the demo. Memory only: every refresh (or 「重置演示」)
 * restores the seed. Screens never read seed.json — they go through api/.
 */
export const useDataStore = defineStore('data', () => {
  const state = ref<SeedData>(cloneSeed())
  const revision = ref(1)

  const users = computed(() => state.value.users)
  const projects = computed(() => state.value.projects)
  const projectMembers = computed(() => state.value.project_members)
  const equipmentTypes = computed(() => state.value.equipment_types)
  const equipmentInstances = computed(() => state.value.equipment_instances)
  const borrowRequests = computed(() => state.value.borrow_requests)
  const borrowLines = computed(() => state.value.borrow_lines)
  const leadConfirmations = computed(() => state.value.lead_confirmations)
  const reservations = computed(() => state.value.reservations)
  const handoverRecords = computed(() => state.value.handover_records)
  const inspectionRecords = computed(() => state.value.inspection_records)
  const damageRecords = computed(() => state.value.damage_records)
  const lossClosures = computed(() => state.value.loss_closures)
  const evidence = computed(() => state.value.evidence)
  const auditEntries = computed(() => state.value.audit_entries)
  const inboxItems = computed(() => state.value.inbox_items)
  const demoToday = computed(() => state.value.meta.demo_today)

  function reset(): void {
    state.value = cloneSeed()
    revision.value += 1
  }

  function touch(): void {
    revision.value += 1
  }

  return {
    state,
    revision,
    users,
    projects,
    projectMembers,
    equipmentTypes,
    equipmentInstances,
    borrowRequests,
    borrowLines,
    leadConfirmations,
    reservations,
    handoverRecords,
    inspectionRecords,
    damageRecords,
    lossClosures,
    evidence,
    auditEntries,
    inboxItems,
    demoToday,
    reset,
    touch,
  }
})
