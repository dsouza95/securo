import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ config: vi.fn(), subscribe: vi.fn(), unsubscribe: vi.fn() }))
vi.mock('@/lib/api', () => ({ notifications: { push: api } }))

import { disablePush, enablePush, forgetDevice, pushState, resubscribeOnOpen } from '@/lib/web-push'

// A P-256 public key, base64url: 65 bytes, the first one 0x04.
const KEY = 'BA' + 'A'.repeat(85)
const keyBytes = () => {
  const bytes = new Uint8Array(65)
  bytes[0] = 4
  return bytes.buffer
}

function fakeSubscription(endpoint: string, key: ArrayBuffer | null = keyBytes()) {
  return {
    endpoint,
    options: { applicationServerKey: key },
    toJSON: () => ({ endpoint, keys: { p256dh: 'p', auth: 'a' } }),
    unsubscribe: vi.fn(async () => true),
  }
}

let current: ReturnType<typeof fakeSubscription> | null
const pushManager = {
  getSubscription: vi.fn(async () => current),
  subscribe: vi.fn(async () => (current = fakeSubscription('https://web.push.apple.com/new'))),
}
const store = new Map<string, string>()
const notification = { permission: 'default' as NotificationPermission, requestPermission: vi.fn() }

function device({ userAgent = 'Mozilla/5.0 (X11; Linux x86_64)', standalone = false } = {}) {
  const registration = { pushManager }
  vi.stubGlobal('navigator', {
    userAgent,
    maxTouchPoints: 0,
    standalone,
    serviceWorker: { ready: Promise.resolve(registration), getRegistration: async () => registration },
  })
  vi.stubGlobal('window', { PushManager: class {}, Notification: notification, matchMedia: () => ({ matches: standalone }) })
  vi.stubGlobal('Notification', notification)
}

beforeEach(() => {
  current = null
  store.clear()
  notification.permission = 'default'
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => store.set(key, value),
    removeItem: (key: string) => store.delete(key),
  })
  api.config.mockResolvedValue({ public_key: KEY })
  api.subscribe.mockResolvedValue(undefined)
  api.unsubscribe.mockResolvedValue(undefined)
  device()
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

it('only offers push to the iPhone app added to the Home Screen', () => {
  device({ userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)' })
  expect(pushState()).toBe('install')
  device({ userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)', standalone: true })
  expect(pushState()).toBe('off')
})

it('turns on with permission, and the server learns the device', async () => {
  notification.requestPermission.mockImplementation(async () => (notification.permission = 'granted'))
  expect(await enablePush()).toBe('on')
  expect(pushManager.subscribe).toHaveBeenCalledWith({ userVisibleOnly: true, applicationServerKey: expect.any(Uint8Array) })
  expect(api.subscribe).toHaveBeenCalledWith({ endpoint: 'https://web.push.apple.com/new', keys: { p256dh: 'p', auth: 'a' } })
  expect(pushState()).toBe('on')
})

it('stays off when permission is refused', async () => {
  notification.requestPermission.mockImplementation(async () => (notification.permission = 'denied'))
  expect(await enablePush()).toBe('blocked')
  expect(api.subscribe).not.toHaveBeenCalled()
  expect(pushState()).toBe('blocked')
})

it('subscribes again on open after iOS dropped the subscription', async () => {
  notification.permission = 'granted'
  store.set('securo.webPush', 'on')
  await resubscribeOnOpen()
  expect(pushManager.subscribe).toHaveBeenCalledOnce()
  expect(api.subscribe).toHaveBeenCalledOnce()
  // Still there: only the server is told again.
  await resubscribeOnOpen()
  expect(pushManager.subscribe).toHaveBeenCalledOnce()
  expect(api.subscribe).toHaveBeenCalledTimes(2)
})

it('replaces a subscription made with another key', async () => {
  notification.permission = 'granted'
  store.set('securo.webPush', 'on')
  const old = fakeSubscription('https://web.push.apple.com/old', new Uint8Array(65).buffer)
  current = old
  await resubscribeOnOpen()
  expect(old.unsubscribe).toHaveBeenCalled()
  expect(api.subscribe).toHaveBeenCalledWith(expect.objectContaining({ endpoint: 'https://web.push.apple.com/new' }))
})

it('does nothing on open for a device that never turned push on', async () => {
  notification.permission = 'granted'
  await resubscribeOnOpen()
  expect(api.config).not.toHaveBeenCalled()
})

it('turning off drops the device even when the server is unreachable', async () => {
  notification.permission = 'granted'
  store.set('securo.webPush', 'on')
  const subscription = fakeSubscription('https://web.push.apple.com/x')
  current = subscription
  api.unsubscribe.mockRejectedValue(new Error('offline'))
  await expect(disablePush()).rejects.toThrow('offline')
  expect(subscription.unsubscribe).toHaveBeenCalled()
  expect(pushState()).toBe('off')
})

it('signing out drops the device', async () => {
  store.set('securo.webPush', 'on')
  const subscription = fakeSubscription('https://web.push.apple.com/x')
  current = subscription
  await forgetDevice()
  expect(subscription.unsubscribe).toHaveBeenCalled()
  expect(store.has('securo.webPush')).toBe(false)
})
