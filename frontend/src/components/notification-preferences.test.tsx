import { screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { NotificationPreferences } from '@/components/notification-preferences'
import { renderWithProviders, t } from '@/test/utils'
import type { NotificationPreference } from '@/types'

vi.mock('@/contexts/workspace-context', () => ({
  useWorkspace: () => ({ current: { id: 'ws-1', name: 'Home' } }),
}))
const flags = vi.hoisted(() => ({ webPushEnabled: true }))
vi.mock('@/hooks/use-feature-flags', () => ({ useFeatureFlags: () => flags }))
const api = vi.hoisted(() => ({ preferences: vi.fn(), setPreference: vi.fn() }))
vi.mock('@/lib/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/api')>()),
  notifications: api,
}))
const push = vi.hoisted(() => ({ pushState: vi.fn(), enablePush: vi.fn(), disablePush: vi.fn() }))
vi.mock('@/lib/web-push', () => push)

const budget = t('notifications.kind.budget_threshold.label')
const device = t('notifications.push.title')
let rows: NotificationPreference[]

beforeEach(() => {
  flags.webPushEnabled = true
  rows = [{ kind: 'budget_threshold', channels: { in_app: true } }]
  api.preferences.mockImplementation(async () => rows)
  api.setPreference.mockResolvedValue(undefined)
  push.pushState.mockReturnValue('off')
})
afterEach(() => vi.clearAllMocks())

it('turns push on for this device, then offers it per kind', async () => {
  push.enablePush.mockImplementation(async () => {
    rows = [{ kind: 'budget_threshold', channels: { in_app: true, web_push: true } }]
    return 'on'
  })
  const { user } = renderWithProviders(<NotificationPreferences />)
  const toggle = await screen.findByRole('switch', { name: device })
  expect(toggle).toHaveAttribute('aria-checked', 'false')
  // One channel only: the kind's switch is named by the kind alone.
  expect(screen.getByRole('switch', { name: budget })).toBeInTheDocument()

  await user.click(toggle)
  expect(push.enablePush).toHaveBeenCalledOnce()
  expect(await screen.findByRole('switch', { name: `${budget} ${t('notifications.channel.web_push')}` })).toHaveAttribute(
    'aria-checked',
    'true',
  )
  expect(screen.getByRole('switch', { name: device })).toHaveAttribute('aria-checked', 'true')
})

it('saves a kind on the push channel', async () => {
  rows = [{ kind: 'budget_threshold', channels: { in_app: true, web_push: true } }]
  push.pushState.mockReturnValue('on')
  const { user } = renderWithProviders(<NotificationPreferences />)
  await user.click(await screen.findByRole('switch', { name: `${budget} ${t('notifications.channel.web_push')}` }))
  await waitFor(() =>
    expect(api.setPreference).toHaveBeenCalledWith(
      { kind: 'budget_threshold', channel: 'web_push', enabled: false, workspaceId: 'ws-1' },
      expect.anything(),
    ),
  )
})

it('turns push off for this device', async () => {
  push.pushState.mockReturnValueOnce('on').mockReturnValue('off')
  push.disablePush.mockResolvedValue(undefined)
  const { user } = renderWithProviders(<NotificationPreferences />)
  await user.click(await screen.findByRole('switch', { name: device }))
  expect(push.disablePush).toHaveBeenCalledOnce()
  await waitFor(() => expect(screen.getByRole('switch', { name: device })).toHaveAttribute('aria-checked', 'false'))
})

it('tells an iPhone in the browser to add the app to the Home Screen', async () => {
  push.pushState.mockReturnValue('install')
  renderWithProviders(<NotificationPreferences />)
  expect(await screen.findByText(t('notifications.push.installFirst'))).toBeInTheDocument()
  expect(screen.queryByRole('switch', { name: device })).not.toBeInTheDocument()
})

it('says nothing of push when the instance has it off', async () => {
  flags.webPushEnabled = false
  renderWithProviders(<NotificationPreferences />)
  expect(await screen.findByRole('switch', { name: budget })).toBeInTheDocument()
  expect(screen.queryByText(device)).not.toBeInTheDocument()
})
