/* Push notifications (ADR 0051). Imported by the generated service worker
 * (vite.config.ts, workbox.importScripts), so it runs with the app closed.
 * The server writes the text: a title, a line and where a tap leads. */

self.addEventListener('push', (event) => {
  let message = {}
  try {
    message = event.data ? event.data.json() : {}
  } catch {
    message = {}
  }
  // iOS revokes the subscription of a page that receives a push and shows nothing.
  event.waitUntil(
    self.registration.showNotification(message.title || 'Securo', {
      body: message.body || '',
      icon: '/icon-192x192.png',
      badge: '/icon-192x192.png',
      tag: message.tag,
      data: { url: message.url || '/notifications' },
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = new URL((event.notification.data && event.notification.data.url) || '/', self.location.origin)
  // Only somewhere in this app.
  if (target.origin !== self.location.origin) return
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      for (const client of windows) {
        if (new URL(client.url).origin !== self.location.origin) continue
        await client.focus()
        if ('navigate' in client) await client.navigate(target.href)
        return
      }
      await self.clients.openWindow(target.href)
    })(),
  )
})
