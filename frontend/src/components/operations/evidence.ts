import { getApiBaseUrl, isModuleReal } from '@/api/config'

/**
 * Placeholder photo catalogue for the demo evidence picker and auth URL resolution.
 *
 * Every placeholder reference lives under public/placeholders/. Real uploads return
 * private storage keys served through GET /api/files/{evidence_id}.
 */

export interface PreviewImage {
  id: string
  src: string
  caption?: string
}

export const MAX_EVIDENCE_BYTES = 5 * 1024 * 1024

export interface PlaceholderPhoto {
  id: string
  label: string
  /** Object reference as stored by the evidence record (no leading slash). */
  reference: string
}

export const PLACEHOLDER_PHOTOS: PlaceholderPhoto[] = [
  { id: 'handover', label: '库房出库总体照', reference: 'placeholders/prj-0001-checkout.svg' },
  { id: 'cam-0001', label: 'CAM-0001 机身', reference: 'placeholders/cam-0001-baseline.svg' },
  { id: 'cam-0003', label: 'CAM-0003 机身', reference: 'placeholders/cam-0003-baseline.svg' },
  { id: 'damage', label: 'CAM-0003 损坏特写', reference: 'placeholders/cam-0003-damage.svg' },
  { id: 'len-0002', label: 'LEN-0002 镜身', reference: 'placeholders/len-0002-baseline.svg' },
  { id: 'sup-0001', label: 'SUP-0001 三脚架', reference: 'placeholders/sup-0001-baseline.svg' },
]

/** Resolve a stored object reference (or evidence_id in real mode) to a renderable URL. */
export function assetSrc(reference: string, evidenceId?: string): string {
  if (!reference) {
    return evidenceId && isModuleReal('files')
      ? `${getApiBaseUrl()}/files/${encodeURIComponent(evidenceId)}`
      : ''
  }
  if (reference.startsWith('/') || reference.startsWith('data:') || reference.startsWith('blob:')) {
    return reference
  }
  if (/^https?:\/\//i.test(reference)) return reference
  if (reference.startsWith('placeholders/')) return `/${reference}`
  if (evidenceId && isModuleReal('files')) {
    return `${getApiBaseUrl()}/files/${encodeURIComponent(evidenceId)}`
  }
  if (isModuleReal('files')) {
    return `${getApiBaseUrl()}/files/${encodeURIComponent(reference)}`
  }
  return `/${reference}`
}
