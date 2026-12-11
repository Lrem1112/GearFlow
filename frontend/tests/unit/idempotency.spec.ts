import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  clearIdempotencyKey,
  generateUuidV4,
  getOrCreateIdempotencyKey,
  resetAllIdempotencyKeys,
} from '@/api/idempotency'

const UUID_V4_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/

describe('idempotency key manager', () => {
  beforeEach(() => {
    resetAllIdempotencyKeys()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('generates valid unique RFC 4122 v4 UUIDs with native or fallback CSPRNG', () => {
    const a = generateUuidV4()
    const b = generateUuidV4()
    expect(a).toMatch(UUID_V4_RE)
    expect(b).toMatch(UUID_V4_RE)
    expect(a).not.toBe(b)

    // Non-HTTPS LAN origins lack crypto.randomUUID and fall back to getRandomValues.
    vi.stubGlobal('crypto', {
      getRandomValues: (arr: Uint8Array) => {
        for (let i = 0; i < arr.length; i += 1) arr[i] = (i * 37 + 11) & 0xff
        return arr
      },
    })
    const fallback = generateUuidV4()
    expect(fallback).toMatch(UUID_V4_RE)
  })

  it('reuses the exact same key on retry with same (scope, fingerprint) and rotates on new intent', () => {
    const k1 = getOrCreateIdempotencyKey('approve:REQ-0004', '{"version":1}')
    const k2 = getOrCreateIdempotencyKey('approve:REQ-0004', '{"version":1}')
    expect(k2).toBe(k1)

    // Different intent in same scope -> new key
    const k3 = getOrCreateIdempotencyKey('approve:REQ-0004', '{"version":2}')
    expect(k3).not.toBe(k1)

    // Different scope -> isolated key
    const otherScope = getOrCreateIdempotencyKey('reject:REQ-0004', '{"version":2}')
    expect(otherScope).not.toBe(k3)
  })

  it('clears individual scope or all scopes', () => {
    const k1 = getOrCreateIdempotencyKey('scope-a', 'fp-1')
    const k2 = getOrCreateIdempotencyKey('scope-b', 'fp-1')

    clearIdempotencyKey('scope-a')
    expect(getOrCreateIdempotencyKey('scope-a', 'fp-1')).not.toBe(k1)
    expect(getOrCreateIdempotencyKey('scope-b', 'fp-1')).toBe(k2)

    resetAllIdempotencyKeys()
    expect(getOrCreateIdempotencyKey('scope-b', 'fp-1')).not.toBe(k2)
  })
})
