import type { ApiError } from '@/api'

/** Demo overrides carry operator-facing text; screens show a user-facing reason instead. */
export function errorReason(error: ApiError | null): string {
  if (!error) return ''
  if (error.code === 'DEMO_ERROR') return '服务暂时不可用，请稍后重试。'
  if (error.code === 'DEMO_FORBIDDEN') return '当前账号无权访问该页。'
  return error.message
}

/** True when a command failed because server state/version moved ahead of the UI. */
export function isConflictError(error: ApiError): boolean {
  return (
    error.code === 'CONFLICT_VERSION' ||
    error.code === 'BATCH_STATE_INVALID' ||
    error.code === 'LINE_STATE_INVALID'
  )
}
