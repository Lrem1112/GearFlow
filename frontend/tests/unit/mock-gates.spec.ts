import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { setApiConfigOverride } from '@/api/config'
import { ApiError } from '@/api/errors'
import * as mock from '@/api/mock'
import { useAuthStore } from '@/stores/auth'
import { useDataStore } from '@/stores/data'

async function flushMock<T>(promise: Promise<T>): Promise<T> {
  // Attach rejection handler before advancing timers so Vitest does not flag an unhandled rejection.
  const settled = promise.then(
    (value) => ({ ok: true as const, value }),
    (error: unknown) => ({ ok: false as const, error }),
  )
  await vi.advanceTimersByTimeAsync(700)
  const outcome = await settled
  if (!outcome.ok) throw outcome.error
  return outcome.value
}

describe('mock domain gates & business invariants', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    localStorage.clear()
    setApiConfigOverride({ mode: 'mock', enableDemoTools: true })
    setActivePinia(createPinia())
    useDataStore().reset()
  })

  afterEach(() => {
    setApiConfigOverride(null)
    vi.useRealTimers()
  })

  it('enforces approval avoidance when equipment manager is also project lead', async () => {
    const auth = useAuthStore()
    // PRJ-0001 has equipment_lead_id = 'u-manager-li' (who is also an equipment_manager).
    expect(auth.switchAccount('u-manager-li')).toBe(true)

    await expect(flushMock(mock.recordReview('LINE-0009', 1))).rejects.toMatchObject({
      code: 'FORBIDDEN',
    })
    await expect(flushMock(mock.approveBatch('REQ-0002', 2))).rejects.toMatchObject({
      code: 'FORBIDDEN',
    })
  })

  it('rejects stale line revision or batch version with CONFLICT_VERSION and latestState', async () => {
    const auth = useAuthStore()
    expect(auth.switchAccount('u-manager-zhao')).toBe(true)

    let caughtLine: unknown
    try {
      await flushMock(mock.recordReview('LINE-0011', 99))
    } catch (error) {
      caughtLine = error
    }
    expect(caughtLine).toBeInstanceOf(ApiError)
    expect((caughtLine as ApiError).code).toBe('CONFLICT_VERSION')
    expect((caughtLine as ApiError).currentVersion).toBe(1)
    expect((caughtLine as ApiError).latestState).toBeTruthy()

    let caughtBatch: unknown
    try {
      await flushMock(mock.approveBatch('REQ-0004', 99))
    } catch (error) {
      caughtBatch = error
    }
    expect(caughtBatch).toBeInstanceOf(ApiError)
    expect((caughtBatch as ApiError).code).toBe('CONFLICT_VERSION')
    expect((caughtBatch as ApiError).currentVersion).toBe(1)
    expect((caughtBatch as ApiError).latestState).toMatchObject({
      request: { request_id: 'REQ-0004', version: 1 },
    })
  })

  it('requires all lines reviewed and zero conflicts before whole-batch approval and writes reservations', async () => {
    const auth = useAuthStore()
    const data = useDataStore()
    expect(auth.switchAccount('u-manager-zhao')).toBe(true)

    // REQ-0004 starts with unreviewed lines LINE-0011 & LINE-0012.
    await expect(flushMock(mock.approveBatch('REQ-0004', 1))).rejects.toMatchObject({
      code: 'GATE_REVIEW_INCOMPLETE',
    })

    const batchReviewRes = await flushMock(mock.batchReview('REQ-0004', 1))
    expect(batchReviewRes.affected).toBe(2)

    // LINE-0011 (LGT-0002) conflicts with PRJ-0001; approval stays blocked until resolved.
    await expect(flushMock(mock.approveBatch('REQ-0004', 1))).rejects.toMatchObject({
      code: 'GATE_AVAILABILITY',
    })

    // Cancelling the conflicting line bumps batch version to 2 and clears the schedule gate.
    await flushMock(mock.cancelLine('LINE-0011', 1))
    const approved = await flushMock(mock.approveBatch('REQ-0004', 2))
    expect(approved.request.request_status).toBe('approved')
    expect(approved.request.version).toBe(3)

    const resForLine12 = data.state.reservations.find((r) => r.line_id === 'LINE-0012')
    expect(resForLine12?.reservation_status).toBe('valid')
  })

  it('decouples physical receive from photo upload and blocks abnormal damage without close-up evidence', async () => {
    const auth = useAuthStore()
    const data = useDataStore()
    expect(auth.switchAccount('u-manager-zhao')).toBe(true)

    // LINE-0005 has a return declaration with location; receiving succeeds without uploading a photo first.
    await flushMock(mock.receive(['LINE-0005'], { location_description: 'B1 归还柜台' }))
    const line5 = data.state.borrow_lines.find((l) => l.line_id === 'LINE-0005')
    expect(line5?.line_status).toBe('awaiting_inspection')

    // Abnormal damage inspection requires at least one damage_closeup uploaded evidence.
    await expect(
      flushMock(
        mock.inspect('LINE-0006', {
          result: 'abnormal',
          missing_items: [],
          evidence_ids: [],
          damage: {
            severity: 'minor',
            description: '镜筒边缘磕碰掉漆',
            responsibility_kind: 'user',
            responsible_user_id: 'u-lead-chen',
          },
        }),
      ),
    ).rejects.toMatchObject({
      code: 'GATE_EVIDENCE_REQUIRED',
    })
  })

  it('records standardized audit actions for completeRepair and retireDevice', async () => {
    const auth = useAuthStore()
    const data = useDataStore()
    expect(auth.switchAccount('u-manager-zhao')).toBe(true)

    // CAM-0003 starts as under_repair.
    await flushMock(
      mock.retireDevice('CAM-0003', { kind: 'damage_scrap', reason: '主板维修成本过高' }),
    )
    const cam3 = data.state.equipment_instances.find((i) => i.instance_id === 'CAM-0003')
    expect(cam3?.physical_status).toBe('retired')
    expect(
      data.state.audit_entries.some(
        (entry) => entry.action === 'retire_device' && entry.target_id === 'CAM-0003',
      ),
    ).toBe(true)

    // Reset seed and verify complete_repair on CAM-0003.
    data.reset()
    await flushMock(mock.completeRepair('CAM-0003', '更换主板后校焦正常'))
    const repaired = data.state.equipment_instances.find((i) => i.instance_id === 'CAM-0003')
    expect(repaired?.physical_status).toBe('available')
    expect(
      data.state.audit_entries.some(
        (entry) => entry.action === 'complete_repair' && entry.target_id === 'CAM-0003',
      ),
    ).toBe(true)
  })

  it('returns SuggestResponse structure from AI suggest and marks unmatched types appropriately', async () => {
    const auth = useAuthStore()
    expect(auth.switchAccount('u-lead-chen')).toBe(true)

    const res = await flushMock(
      mock.suggest('需要夜景人物访谈双机位和三脚架稳定设备', 'PRJ-0001', {
        api_key: 'sk-test',
      }),
    )
    expect(res.degraded).toBe(false)
    expect(res.quota_remaining).toBe(20)
    expect(res.suggestions.length).toBeGreaterThan(0)
    for (const item of res.suggestions) {
      expect(['match', 'unknown', 'conflict']).toContain(item.compatibility)
      if (!item.matched) {
        expect(item.compatibility).toBe('unknown')
      }
    }
  })

  it('refuses AI suggestions without a client-supplied key (BYOK)', async () => {
    const auth = useAuthStore()
    expect(auth.switchAccount('u-lead-chen')).toBe(true)

    await expect(
      flushMock(mock.suggest('需要夜景人物访谈双机位')),
    ).rejects.toMatchObject({ code: 'AI_KEY_REQUIRED' })
  })
})
