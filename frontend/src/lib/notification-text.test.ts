import { expect, it } from 'vitest'

import { describeNotification, notificationTarget } from '@/lib/notification-text'
import type { AppNotification } from '@/types'

it('sends a kind this bundle does not know to the page with all of them', () => {
  expect(notificationTarget({ kind: 'from_a_newer_server', data: {} } as unknown as AppNotification)).toBe('/notifications')
})

const context = {
  t: ((key: string, values?: Record<string, unknown>) => `${key} ${JSON.stringify(values ?? {})}`) as never,
  date: (iso: string) => iso,
  money: (amount: string, currency: string) => `${currency} ${amount}`,
}

const food = { category_id: 'c1', name: 'Food', threshold: 60, actual: '65.00', budget: '100.00' }
const fun = { category_id: 'c2', name: 'Leisure', threshold: 100, actual: '120.00', budget: '100.00' }

function budgetAlert(data: unknown): AppNotification {
  return { kind: 'budget_threshold', data } as AppNotification
}

it('says one budget with its amounts', () => {
  const said = describeNotification(budgetAlert({ month: '2026-12-01', currency: 'BRL', budgets: [food] }), context)
  expect(said.title).toBe('notifications.budget.close {"name":"Food","percent":65}')
  expect(said.detail).toBe('notifications.budget.detail {"actual":"BRL 65.00","budget":"BRL 100.00"}')
})

it('says several budgets that moved on the same day in one line', () => {
  const said = describeNotification(budgetAlert({ month: '2026-12-01', currency: 'BRL', budgets: [fun, food] }), context)
  expect(said.title).toBe('notifications.budget.several {"number":2}')
  expect(said.detail).toBe('Leisure 120% · Food 65%')
})

it('still says an alert kept from before budgets were told together', () => {
  const said = describeNotification(budgetAlert({ ...fun, month: '2026-11-01', currency: 'BRL' }), context)
  expect(said.title).toBe('notifications.budget.reached {"name":"Leisure"}')
})
