import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ renew: vi.fn() }))
vi.mock('@/lib/api', () => ({ auth: api }))

import { renewalDue, renewSessionIfDue } from '@/lib/session-renewal'

const DAY = 86400
const NOW = 1_800_000_000

function token(claims: Record<string, unknown>): string {
  const part = (value: object) => btoa(JSON.stringify(value)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
  return `${part({ alg: 'HS256', typ: 'JWT' })}.${part({ sub: 'u', ...claims })}.signature`
}

const store = new Map<string, string>()

beforeEach(() => {
  store.clear()
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => void store.set(key, value),
    removeItem: (key: string) => void store.delete(key),
  })
  vi.useFakeTimers({ now: NOW * 1000 })
  api.renew.mockReset()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('is due past half its life, not before', () => {
  const week = token({ iat: NOW - 3 * DAY, exp: NOW + 4 * DAY })
  expect(renewalDue(week, NOW)).toBe(false)
  expect(renewalDue(week, NOW + 0.5 * DAY)).toBe(true)
})

it('renews a token issued before tokens carried iat', () => {
  expect(renewalDue(token({ exp: NOW + DAY }), NOW)).toBe(true)
})

it('never renews an expired, unreadable or open-ended token', () => {
  expect(renewalDue(token({ iat: NOW - 2 * DAY, exp: NOW - 1 }), NOW)).toBe(false)
  expect(renewalDue('not-a-jwt', NOW)).toBe(false)
  expect(renewalDue(token({ iat: NOW - DAY }), NOW)).toBe(false)
})

it('stores the new token when due', async () => {
  store.set('token', token({ iat: NOW - 20 * 3600, exp: NOW + 4 * 3600 }))
  api.renew.mockResolvedValue({ access_token: 'fresh', token_type: 'bearer' })
  await expect(renewSessionIfDue()).resolves.toBe('fresh')
  expect(store.get('token')).toBe('fresh')
})

it('leaves a fresh token alone', async () => {
  store.set('token', token({ iat: NOW - 3600, exp: NOW + 23 * 3600 }))
  await expect(renewSessionIfDue()).resolves.toBeNull()
  expect(api.renew).not.toHaveBeenCalled()
})

it('asks once for calls that overlap', async () => {
  store.set('token', token({ exp: NOW + 3600 }))
  api.renew.mockResolvedValue({ access_token: 'fresh', token_type: 'bearer' })
  await Promise.all([renewSessionIfDue(), renewSessionIfDue()])
  expect(api.renew).toHaveBeenCalledTimes(1)
})

it('keeps a sign-out or another sign-in that happened meanwhile', async () => {
  store.set('token', token({ exp: NOW + 3600 }))
  api.renew.mockImplementation(async () => {
    store.set('token', 'someone-else')
    return { access_token: 'fresh', token_type: 'bearer' }
  })
  await expect(renewSessionIfDue()).resolves.toBeNull()
  expect(store.get('token')).toBe('someone-else')
})

it('is quiet when the server is unreachable', async () => {
  const stored = token({ exp: NOW + 3600 })
  store.set('token', stored)
  api.renew.mockRejectedValue(new Error('offline'))
  await expect(renewSessionIfDue()).resolves.toBeNull()
  expect(store.get('token')).toBe(stored)
})
