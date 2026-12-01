import { notifications as notificationsApi } from '@/lib/api'

/**
 * Push notifications on this device (ADR 0051). The browser keeps the
 * subscription, the server keeps where to send; this keeps them in step.
 *
 * iOS drops subscriptions without telling the page, so a device that turned
 * push on subscribes again on every open (`resubscribeOnOpen`). Alerts stay in
 * the app as well: push is one more way out, never the only one.
 */

/** This browser turned push on for the person signed in. */
const STORAGE_KEY = 'securo.webPush'

export type PushState = 'unsupported' | 'install' | 'blocked' | 'off' | 'on'

function isIos(): boolean {
  const { userAgent, maxTouchPoints } = navigator
  // iPadOS asks for desktop sites and says it is a Mac.
  return /iPad|iPhone|iPod/.test(userAgent) || (/Macintosh/.test(userAgent) && maxTouchPoints > 1)
}

function isInstalled(): boolean {
  return (
    window.matchMedia?.('(display-mode: standalone)').matches === true ||
    (navigator as Navigator & { standalone?: boolean }).standalone === true
  )
}

export function pushSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    'serviceWorker' in navigator &&
    'PushManager' in window &&
    'Notification' in window
  )
}

/** What this device can do now, for the switch in the preferences. */
export function pushState(): PushState {
  // On iOS, only the app added to the Home Screen gets push at all.
  if (isIos() && !isInstalled()) return 'install'
  if (!pushSupported()) return 'unsupported'
  if (Notification.permission === 'denied') return 'blocked'
  return localStorage.getItem(STORAGE_KEY) === 'on' && Notification.permission === 'granted' ? 'on' : 'off'
}

function decodeKey(base64url: string): Uint8Array<ArrayBuffer> {
  const base64 = base64url.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(base64url.length / 4) * 4, '=')
  const raw = atob(base64)
  const bytes = new Uint8Array(new ArrayBuffer(raw.length))
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i)
  return bytes
}

function sameKey(current: ArrayBuffer | null, expected: Uint8Array): boolean {
  if (!current) return false
  const bytes = new Uint8Array(current)
  return bytes.length === expected.length && bytes.every((byte, i) => byte === expected[i])
}

/** Subscribe the browser, if it isn't already with this instance's key, and tell the server. */
async function sync(): Promise<void> {
  const { public_key } = await notificationsApi.push.config()
  const key = decodeKey(public_key)
  const registration = await navigator.serviceWorker.ready
  let subscription = await registration.pushManager.getSubscription()
  if (subscription && !sameKey(subscription.options.applicationServerKey, key)) {
    // The instance changed its key: the old subscription can't be sent to.
    await subscription.unsubscribe()
    subscription = null
  }
  subscription ??= await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key })
  await notificationsApi.push.subscribe(subscription.toJSON())
}

/** Turn push on here. Call it from the click itself: iOS asks for permission only then. */
export async function enablePush(): Promise<PushState> {
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') return permission === 'denied' ? 'blocked' : 'off'
  await sync()
  localStorage.setItem(STORAGE_KEY, 'on')
  return 'on'
}

/** Turn push off here: the server forgets the device, and the browser drops it. */
export async function disablePush(): Promise<void> {
  localStorage.removeItem(STORAGE_KEY)
  const registration = await navigator.serviceWorker.getRegistration()
  const subscription = await registration?.pushManager.getSubscription()
  if (!subscription) return
  try {
    await notificationsApi.push.unsubscribe(subscription.endpoint)
  } finally {
    // Even if the server wasn't reached: the push service answers "gone" from
    // now on, and the server forgets the device on the next push.
    await subscription.unsubscribe()
  }
}

/** On every open of a device that turned push on. Quiet: the next open tries again. */
export async function resubscribeOnOpen(): Promise<void> {
  if (!pushSupported() || pushState() !== 'on') return
  try {
    await sync()
  } catch {
    // Offline, or the server turned push off.
  }
}

/**
 * Signing out: this device stops showing the person's notifications. Only the
 * browser drops it, as the token is gone by now; the server forgets the
 * device the first time the push service answers that it is gone.
 */
export async function forgetDevice(): Promise<void> {
  if (!pushSupported() || localStorage.getItem(STORAGE_KEY) !== 'on') return
  localStorage.removeItem(STORAGE_KEY)
  try {
    const registration = await navigator.serviceWorker.getRegistration()
    await (await registration?.pushManager.getSubscription())?.unsubscribe()
  } catch {
    // Nothing more to do here.
  }
}
