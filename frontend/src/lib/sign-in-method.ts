/**
 * How this device last signed in, so the login screen can lead with a passkey
 * for someone who uses one (ADR 0053).
 *
 * After a session ran out the screen asks for the passkey straight away; after
 * someone signed out on purpose it only puts the passkey first, so signing out
 * doesn't sign them back in.
 */

const METHOD_KEY = 'securo.signInMethod'
const SIGNED_OUT_KEY = 'securo.signedOut'

export function rememberSignIn(method: 'passkey' | 'password'): void {
  localStorage.setItem(METHOD_KEY, method)
  localStorage.removeItem(SIGNED_OUT_KEY)
}

export function rememberSignOut(): void {
  localStorage.setItem(SIGNED_OUT_KEY, '1')
}

/** Lead with the passkey: this device last signed in with one. */
export function passkeyFirst(): boolean {
  return localStorage.getItem(METHOD_KEY) === 'passkey'
}

/** Ask for the passkey on open: as above, and nobody signed out since. */
export function askForPasskeyOnOpen(): boolean {
  return passkeyFirst() && localStorage.getItem(SIGNED_OUT_KEY) !== '1'
}
