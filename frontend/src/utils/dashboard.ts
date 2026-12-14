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
  const forbiddenProjectIds = new Set<string>()
  const perProject = await Promise.all(
    projects.map((project) =>
      fetchBatches(project.project_id).catch((reason: unknown) => {
        if (isApiError(reason) && reason.code === 'FORBIDDEN') {
          forbiddenProjectIds.add(project.project_id)
          return [] as Batch[]
        }
        throw reason
      }),
    ),
  )
  return { batches: perProject.flat(), forbiddenProjectIds }
}
