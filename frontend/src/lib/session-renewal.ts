import { auth } from '@/lib/api'

/**
 * A session in use stays signed in (ADR 0052). A session token lasts
 * `ACCESS_TOKEN_EXPIRE_MINUTES` from when it was issued; past half of that,
 * the app swaps it for a new one. A token left unused still runs out.
 */

/** How often an open app looks, besides on start and when it comes back to view. */
export const CHECK_EVERY_MS = 15 * 60 * 1000

function claims(token: string): { iat?: unknown; exp?: unknown } | null {
  try {
    const payload = token.split('.')[1]
    const base64 = payload.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(payload.length / 4) * 4, '=')
    return JSON.parse(atob(base64))
  } catch {
    return null
  }
}

/** Past half its life, or issued before tokens said when. Never an expired one: it can't renew. */
export function renewalDue(token: string, nowSeconds = Date.now() / 1000): boolean {
  const { iat, exp } = claims(token) ?? {}
  if (typeof exp !== 'number' || exp <= nowSeconds) return false
  if (typeof iat !== 'number') return true
  return nowSeconds >= iat + (exp - iat) / 2
}

let inFlight: Promise<string | null> | null = null

/**
 * Store a new token when the stored one is due. Resolves to the new token, or
 * to null when nothing changed. Quiet on failure: the next check tries again,
 * and a session the server rejects ends through the usual 401.
 */
export function renewSessionIfDue(): Promise<string | null> {
  if (inFlight) return inFlight
  const token = localStorage.getItem('token')
  if (!token || !renewalDue(token)) return Promise.resolve(null)
  inFlight = auth
    .renew()
    .then(({ access_token }) => {
      // Signed out, or in as someone else, while it was on its way.
      if (localStorage.getItem('token') !== token) return null
      localStorage.setItem('token', access_token)
      return access_token
    })
    .catch(() => null)
    .finally(() => {
      inFlight = null
    })
  return inFlight
}
