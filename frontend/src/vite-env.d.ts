/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_MODE?: 'mock' | 'real' | 'hybrid'
  readonly VITE_API_REAL_MODULES?: string
  readonly VITE_API_BASE_URL?: string
  readonly VITE_ENABLE_DEMO_TOOLS?: 'true' | 'false'
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
