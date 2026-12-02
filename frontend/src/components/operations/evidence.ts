/**
 * Placeholder photo catalogue for the demo evidence picker.
 *
 * The prototype never uploads a real file: the operator picks one of the bundled
 * placeholder images and the screen calls api.uploadEvidence() with that object
 * reference, exactly like the production adapter would with a stored object key.
 * Every reference lives under public/placeholders/.
 */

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

/** Resolve a stored object reference to a URL the demo can render. */
export function assetSrc(reference: string): string {
  if (!reference) return ''
  if (reference.startsWith('/') || reference.startsWith('data:') || reference.startsWith('blob:')) {
    return reference
  }
  if (/^https?:\/\//i.test(reference)) return reference
  return `/${reference}`
}
