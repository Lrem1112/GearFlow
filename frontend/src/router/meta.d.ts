import type { SystemRole } from '@/types/entities'

declare module 'vue-router' {
  interface RouteMeta {
    public?: boolean
    code?: string
    title?: string
    roles?: SystemRole[]
    screenMode?: 'interactive' | 'static' | 'light'
    degradation?: 'operable' | 'readonly' | 'desktop'
  }
}

export {}
