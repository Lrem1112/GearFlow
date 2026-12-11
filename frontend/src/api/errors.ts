export interface ApiErrorOptions {
  status?: number
  requestId?: string
  currentVersion?: number
  latestState?: unknown
}

/** Production-shaped API error: screens switch on `code`, never on message text. */
export class ApiError extends Error {
  readonly code: string
  readonly status?: number
  readonly requestId?: string
  readonly currentVersion?: number
  readonly latestState?: unknown

  constructor(code: string, message: string, options: ApiErrorOptions = {}) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = options.status
    this.requestId = options.requestId
    this.currentVersion = options.currentVersion
    this.latestState = options.latestState
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}

export function toApiError(error: unknown): ApiError {
  if (isApiError(error)) return error
  const message = error instanceof Error ? error.message : '未知错误'
  return new ApiError('UNKNOWN', message)
}
