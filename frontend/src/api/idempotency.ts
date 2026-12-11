const pendingKeys = new Map<string, { fingerprint: string; key: string }>()

/**
 * Generates an RFC 4122 UUID v4. Uses crypto.randomUUID() when available, and falls back
 * to crypto.getRandomValues() so non-HTTPS LAN IP origins (e.g. Android Chrome testing) work.
 */
export function generateUuidV4(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  const bytes = new Uint8Array(16)
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    crypto.getRandomValues(bytes)
  } else {
    for (let i = 0; i < bytes.length; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256)
    }
  }
  // Set version (4) and RFC 4122 variant (10xx) bits.
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

/**
 * Returns the cached Idempotency-Key for the same `(scope, fingerprint)` intent (so retries
 * reuse the exact same key), or allocates a fresh key whenever the intent changes.
 */
export function getOrCreateIdempotencyKey(scope: string, fingerprint: string): string {
  const existing = pendingKeys.get(scope)
  if (existing && existing.fingerprint === fingerprint) {
    return existing.key
  }
  const key = generateUuidV4()
  pendingKeys.set(scope, { fingerprint, key })
  return key
}

export function clearIdempotencyKey(scope: string): void {
  pendingKeys.delete(scope)
}

export function resetAllIdempotencyKeys(): void {
  pendingKeys.clear()
}
