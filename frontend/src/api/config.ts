export type ApiMode = 'mock' | 'real' | 'hybrid'

export type ApiModule =
  | 'auth'
  | 'admin'
  | 'inbox'
  | 'projects'
  | 'review'
  | 'handover'
  | 'inspect'
  | 'assets'
  | 'files'
  | 'ai'

export interface ApiConfigOverride {
  mode?: ApiMode
  realModules?: ApiModule[]
  baseUrl?: string
  enableDemoTools?: boolean
}

let runtimeOverride: ApiConfigOverride | null = null

function readWindowOverride(): ApiConfigOverride | null {
  if (typeof window === 'undefined') return null
  const candidate = (window as unknown as { __GF_API_CONFIG__?: ApiConfigOverride })
    .__GF_API_CONFIG__
  return candidate && typeof candidate === 'object' ? candidate : null
}

/** Test-only hook for unit/contract specs without reloading Vite env. */
export function setApiConfigOverride(override: ApiConfigOverride | null): void {
  runtimeOverride = override
}

export function getApiMode(): ApiMode {
  const override = runtimeOverride?.mode ?? readWindowOverride()?.mode
  if (override === 'mock' || override === 'real' || override === 'hybrid') return override
  const raw = import.meta.env.VITE_API_MODE
  if (raw === 'real' || raw === 'hybrid') return raw
  return 'mock'
}

export function getRealModules(): Set<ApiModule> {
  const overrideModules = runtimeOverride?.realModules ?? readWindowOverride()?.realModules
  if (overrideModules) return new Set(overrideModules)
  const raw = import.meta.env.VITE_API_REAL_MODULES ?? ''
  const entries = raw
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean) as ApiModule[]
  return new Set(entries)
}

export function isModuleReal(module: ApiModule): boolean {
  const mode = getApiMode()
  if (mode === 'real') return true
  if (mode === 'mock') return false
  return getRealModules().has(module)
}

export function getApiBaseUrl(): string {
  const raw =
    runtimeOverride?.baseUrl ??
    readWindowOverride()?.baseUrl ??
    import.meta.env.VITE_API_BASE_URL ??
    '/api'
  const trimmed = raw.trim() || '/api'
  return trimmed.endsWith('/') ? trimmed.slice(0, -1) : trimmed
}

export function isDemoToolsEnabled(): boolean {
  const override = runtimeOverride?.enableDemoTools ?? readWindowOverride()?.enableDemoTools
  if (typeof override === 'boolean') return override
  return import.meta.env.VITE_ENABLE_DEMO_TOOLS !== 'false'
}
