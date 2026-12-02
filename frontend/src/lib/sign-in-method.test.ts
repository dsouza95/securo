import { beforeEach, expect, it, vi } from 'vitest'

import { askForPasskeyOnOpen, passkeyFirst, rememberSignIn, rememberSignOut } from '@/lib/sign-in-method'

const store = new Map<string, string>()

beforeEach(() => {
  store.clear()
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => void store.set(key, value),
    removeItem: (key: string) => void store.delete(key),
  })
})

it('asks for the passkey on a device that last signed in with one', () => {
  rememberSignIn('passkey')
  expect(passkeyFirst()).toBe(true)
  expect(askForPasskeyOnOpen()).toBe(true)
})

it('only puts it first after a sign-out, until the next sign-in', () => {
  rememberSignIn('passkey')
  rememberSignOut()
  expect(passkeyFirst()).toBe(true)
  expect(askForPasskeyOnOpen()).toBe(false)
  rememberSignIn('passkey')
  expect(askForPasskeyOnOpen()).toBe(true)
})

it('leads with the password after a password sign-in, and on a new device', () => {
  expect(passkeyFirst()).toBe(false)
  rememberSignIn('passkey')
  rememberSignIn('password')
  expect(passkeyFirst()).toBe(false)
  expect(askForPasskeyOnOpen()).toBe(false)
})
