import { isApiError } from '@/api'
import type { Batch, Project } from '@/types/entities'

export interface CollectedProjectBatches {
  batches: Batch[]
  forbiddenProjectIds: Set<string>
}

/**
 * Load batches for each project concurrently, skipping project-level FORBIDDEN
 * errors (e.g. draft projects the manager is not a member of) while rethrowing
 * all other failures.
 */
export async function collectProjectBatches(
  projects: Project[],
  fetchBatches: (projectId: string) => Promise<Batch[]>,
): Promise<CollectedProjectBatches> {
  const settled = await Promise.allSettled(
    projects.map((project) => fetchBatches(project.project_id)),
  )
  const batches: Batch[] = []
  const forbiddenProjectIds = new Set<string>()
  settled.forEach((outcome, index) => {
    if (outcome.status === 'fulfilled') {
      batches.push(...outcome.value)
    } else if (isApiError(outcome.reason) && outcome.reason.code === 'FORBIDDEN') {
      const project = projects[index]
      if (project) forbiddenProjectIds.add(project.project_id)
    } else {
      throw outcome.reason
    }
  })
  return { batches, forbiddenProjectIds }
}
