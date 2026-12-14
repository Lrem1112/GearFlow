import { describe, expect, it } from 'vitest'

import { ApiError } from '@/api/errors'
import type { Batch, Project } from '@/types/entities'
import { collectProjectBatches } from '@/utils/dashboard'

function makeProject(projectId: string): Project {
  return {
    project_id: projectId,
    project_code: projectId,
    name: `项目 ${projectId}`,
    creator_id: 'u-lead-chen',
    equipment_lead_id: 'u-lead-chen',
    planned_start: '2026-11-18',
    planned_end: '2026-11-20',
    project_status: 'draft',
    description: '测试项目',
    created_at: '2026-11-17T10:00:00+08:00',
  }
}

function makeBatch(projectId: string, requestId: string): Batch {
  return {
    request: {
      request_id: requestId,
      project_id: projectId,
      request_type: 'initial',
      request_status: 'pending_approval',
      submitted_by: 'u-lead-chen',
      submitted_at: '2026-11-17T10:30:00+08:00',
      approved_by: null,
      decided_at: null,
      reject_reason: null,
      version: 1,
      note: '',
    },
    lines: [],
    review_total: 0,
    review_done: 0,
    can_approve: false,
  }
}

describe('collectProjectBatches', () => {
  it('skips project-level FORBIDDEN responses, tracks forbidden project IDs, and returns accessible batches', async () => {
    const projects = [makeProject('PRJ-0001'), makeProject('PRJ-0003')]
    const accessibleBatch = makeBatch('PRJ-0001', 'REQ-0001')

    const result = await collectProjectBatches(projects, async (projectId) => {
      if (projectId === 'PRJ-0003') {
        throw new ApiError('FORBIDDEN', '无权访问该草稿项目', { status: 403 })
      }
      return [accessibleBatch]
    })

    expect(result.batches).toEqual([accessibleBatch])
    expect([...result.forbiddenProjectIds]).toEqual(['PRJ-0003'])
  })

  it('rethrows non-FORBIDDEN ApiError and unexpected errors instead of swallowing them', async () => {
    const projects = [makeProject('PRJ-0001'), makeProject('PRJ-0002')]

    await expect(
      collectProjectBatches(projects, async (projectId) => {
        if (projectId === 'PRJ-0002') {
          throw new ApiError('INTERNAL_ERROR', '服务端异常', { status: 500 })
        }
        return []
      }),
    ).rejects.toMatchObject({ code: 'INTERNAL_ERROR', status: 500 })

    await expect(
      collectProjectBatches(projects, async () => {
        throw new Error('network down')
      }),
    ).rejects.toThrow('network down')
  })

  it('rejects fail-fast on non-FORBIDDEN errors without waiting for slow sibling requests', async () => {
    const projects = [makeProject('PRJ-0001'), makeProject('PRJ-0002')]
    const neverSettled = new Promise<Batch[]>(() => {})

    const outcome = await Promise.race([
      collectProjectBatches(projects, async (projectId) => {
        if (projectId === 'PRJ-0001') {
          throw new ApiError('INTERNAL_ERROR', 'fail fast', { status: 500 })
        }
        return neverSettled
      }).catch((err: unknown) => err),
      new Promise<string>((resolve) => setTimeout(() => resolve('timed_out'), 50)),
    ])

    expect(outcome).toBeInstanceOf(ApiError)
    expect((outcome as ApiError).code).toBe('INTERNAL_ERROR')
  })
})
