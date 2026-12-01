import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BellRing } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { useWorkspace } from '@/contexts/workspace-context'
import { useFeatureFlags } from '@/hooks/use-feature-flags'
import { notifications as notificationsApi } from '@/lib/api'
import { isKnownKind, NOTIFICATION_ICONS } from '@/lib/notification-text'
import { disablePush, enablePush, pushState, type PushState } from '@/lib/web-push'
import type { AppNotificationKind, NotificationPreference } from '@/types'

/** Each channel is a switch beside the kind, in this order (ADR 0041). */
const IN_APP = 'in_app'
const WEB_PUSH = 'web_push'
const CHANNELS = [IN_APP, WEB_PUSH] as const

/** Push on this device: the browser subscribes, the server learns where to send (ADR 0051). */
function PushDevice({ onChange }: { onChange: () => void }) {
  const { t } = useTranslation()
  const [state, setState] = useState<PushState>(pushState)
  const [busy, setBusy] = useState(false)
  const toggle = async (next: boolean) => {
    setBusy(true)
    try {
      if (next) {
        setState(await enablePush())
      } else {
        await disablePush()
        setState(pushState())
      }
    } catch {
      setState(pushState())
      toast.error(t(next ? 'notifications.push.enableError' : 'notifications.push.disableError'))
    } finally {
      setBusy(false)
      onChange()
    }
  }
  const notice = { unsupported: 'unsupported', install: 'installFirst', blocked: 'blocked' } as const
  return (
    <div className="flex items-center gap-3 rounded-xl border border-border bg-card px-4 py-3">
      <span
        aria-hidden
        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground"
      >
        <BellRing size={16} />
      </span>
      <div className="min-w-0 flex-1">
        <p id="push-device-label" className="text-sm font-medium">
          {t('notifications.push.title')}
        </p>
        <p className="text-xs text-muted-foreground">
          {state === 'on' || state === 'off' ? t('notifications.push.hint') : t(`notifications.push.${notice[state]}`)}
        </p>
      </div>
      {(state === 'on' || state === 'off') && (
        <Switch
          checked={state === 'on'}
          disabled={busy}
          aria-labelledby="push-device-label"
          onCheckedChange={(next) => void toggle(next)}
        />
      )}
    </div>
  )
}

/** What this person wants to hear of in this workspace, one switch per kind. */
export function NotificationPreferences() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const { current } = useWorkspace()
  const { webPushEnabled } = useFeatureFlags()
  const queryKey = ['notification-preferences', current?.id]
  const { data, isError, refetch } = useQuery({
    queryKey,
    queryFn: notificationsApi.preferences,
    enabled: !!current,
  })
  const put = (change: { kind: AppNotificationKind; channel: string; enabled: boolean; workspaceId?: string }) =>
    queryClient.setQueryData<NotificationPreference[]>(['notification-preferences', change.workspaceId], (rows) =>
      rows?.map((row) =>
        row.kind === change.kind
          ? { ...row, channels: { ...row.channels, [change.channel]: change.enabled } }
          : row,
      ),
    )
  const save = useMutation({
    mutationKey: queryKey,
    // One at a time and in order, so the last click is the last one saved.
    scope: { id: 'notification-preferences' },
    mutationFn: notificationsApi.setPreference,
    // The switch answers at once, and goes back if it could not be saved.
    onMutate: async (change) => {
      await queryClient.cancelQueries({ queryKey })
      put(change)
    },
    onError: (_error, change) => {
      put({ ...change, enabled: !change.enabled })
      toast.error(t('notifications.preferences.saveError'))
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['notifications'] }),
    // After the last of them, what is shown is what was saved.
    onSettled: () => {
      if (queryClient.isMutating({ mutationKey: queryKey }) === 1) return queryClient.invalidateQueries({ queryKey })
    },
  })

  if (isError && !data) {
    return (
      <div className="rounded-xl border border-border bg-card px-6 py-14 text-center text-sm text-muted-foreground">
        <p>{t('notifications.preferences.loadError')}</p>
        <Button variant="outline" size="sm" className="mt-3" onClick={() => void refetch()}>
          {t('common.retry')}
        </Button>
      </div>
    )
  }
  if (!data) return <Skeleton className="h-64 w-full rounded-xl" />

  // Only the channels that reach this person: push once one of their devices has it on.
  const channels = CHANNELS.filter((channel) => data.some((row) => channel in row.channels))
  return (
    <div className="space-y-3">
      {webPushEnabled && <PushDevice onChange={() => void queryClient.invalidateQueries({ queryKey })} />}
      <p className="px-1 text-sm text-muted-foreground">{t('notifications.preferences.hint')}</p>
      {channels.length > 1 && (
        <div aria-hidden className="flex justify-end gap-3 px-4 text-xs font-medium text-muted-foreground">
          {channels.map((channel) => (
            <span key={channel} id={`notification-channel-${channel}`} className="w-9 text-center">
              {t(`notifications.channel.${channel}`)}
            </span>
          ))}
        </div>
      )}
      <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-card">
        {data.filter(({ kind }) => isKnownKind(kind)).map(({ kind, channels: wanted }) => {
          const Icon = NOTIFICATION_ICONS[kind]
          const labelId = `notification-preference-${kind}`
          return (
            <li key={kind} className="flex items-center gap-3 px-4 py-3">
              <span
                aria-hidden
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground"
              >
                <Icon size={16} />
              </span>
              <div className="min-w-0 flex-1">
                <p id={labelId} className="text-sm font-medium">
                  {t(`notifications.kind.${kind}.label`)}
                </p>
                <p className="text-xs text-muted-foreground">{t(`notifications.kind.${kind}.hint`)}</p>
              </div>
              {/* Named by the kind, then by the channel's column when there is more than one. */}
              {channels.map((channel) => (
                <Switch
                  key={channel}
                  checked={!!wanted[channel]}
                  aria-labelledby={channels.length > 1 ? `${labelId} notification-channel-${channel}` : labelId}
                  onCheckedChange={(next) => save.mutate({ kind, channel, enabled: next, workspaceId: current?.id })}
                />
              ))}
            </li>
          )
        })}
      </ul>
    </div>
  )
}
