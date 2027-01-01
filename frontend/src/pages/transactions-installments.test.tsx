/**
 * The installments filter on the transactions page (ADR 0115): `?installments=`
 * narrows the list like the dashboard's filter, from the URL or the filter menu.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'

import TransactionsPage from '@/pages/transactions'
import { renderWithProviders, t } from '@/test/utils'
import type { Transaction } from '@/types'

const api = vi.hoisted(() => ({
  transactions: { list: vi.fn(), update: vi.fn(), delete: vi.fn(), create: vi.fn(), bulkFlag: vi.fn() },
  categories: { list: vi.fn(), listIncludingHidden: vi.fn() },
  categoryGroups: { list: vi.fn() },
  accounts: {
    get: vi.fn(), list: vi.fn(), bills: vi.fn(), summary: vi.fn(),
    update: vi.fn(), runningBalance: vi.fn(),
  },
  recurring: { list: vi.fn() },
  payees: { list: vi.fn() },
  admin: { accountingMode: vi.fn() },
  groups: { get: vi.fn(), list: vi.fn() },
  rules: { create: vi.fn() },
  reconciliation: { suggestions: vi.fn() },
  currencies: { list: vi.fn() },
  settings: { attachments: vi.fn() },
}))

vi.mock('@/lib/api', () => ({
  transactions: api.transactions,
  categories: api.categories,
  categoryGroups: api.categoryGroups,
  accounts: api.accounts,
  recurring: api.recurring,
  payees: api.payees,
  admin: api.admin,
  groups: api.groups,
  rules: api.rules,
  reconciliation: api.reconciliation,
  currencies: api.currencies,
  settings: api.settings,
}))
vi.mock('@/hooks/use-mobile', () => ({ useIsMobile: () => false }))
vi.mock('@/hooks/use-display-locale', () => ({
  useDisplayLocale: () => 'en-US',
  useDisplayLocaleSettled: () => true,
  useDateLocale: () => 'en-US',
}))
vi.mock('@/hooks/use-privacy-mode', () => ({
  usePrivacyMode: () => ({ mask: (value: string) => value, privacyMode: false, MASK: '***' }),
}))
vi.mock('@/contexts/auth-context', () => ({
  useAuth: () => ({ user: { id: 'user-1', preferences: { currency_display: 'BRL' } } }),
}))
vi.mock('@/contexts/workspace-context', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/contexts/workspace-context')>()
  return { ...actual, useWorkspace: () => ({ canWrite: true, hasModule: () => true }) }
})
vi.mock('@/contexts/collection-filter-context', () => ({
  useCollectionFilter: () => ({
    collections: [], activeCollectionId: null, activeCollection: null,
    setActiveCollectionId: () => {}, activeAccountIds: null, activeWalletIds: null,
  }),
}))

function row(id: string, description: string, installment: boolean): Transaction {
  return {
    id, user_id: 'user-1', account_id: 'acc-1', description,
    category_id: null, category: null,
    external_id: null, original_description: null, amount: 42, currency: 'BRL',
    date: '2026-10-08', type: 'debit', source: 'manual', status: 'posted',
    payee: null, payee_id: null, payee_name: null, notes: null,
    transfer_pair_id: null, transfer_counterpart: null,
    amount_primary: null, fx_rate_used: null, fx_fallback: false,
    installment_number: installment ? 2 : null, total_installments: installment ? 6 : null,
    installment_total_amount: null, installment_purchase_date: null, installment_series_id: null,
    bill_id: null, effective_bill_date: null, reporting_date_override: null,
    splits: [], is_ignored: false, exclude_from_pnl: false, is_flagged: false,
    is_paid: true,
  } as Transaction
}

const INSTALLMENT = row('tx-inst', 'Notebook', true)
const PURCHASE = row('tx-once', 'Bakery', false)

beforeEach(() => {
  vi.clearAllMocks()
  vi.setSystemTime(new Date('2026-10-20T12:00:00'))
  // Answer like the server does for each value of the filter.
  api.transactions.list.mockImplementation(async (params: { installments?: string }) => {
    const items = [INSTALLMENT, PURCHASE].filter((tx) =>
      params.installments === 'only' ? tx.total_installments
        : params.installments === 'without' ? !tx.total_installments
          : true)
    return { items, total: items.length, page: 1, limit: 50 }
  })
  api.categories.list.mockResolvedValue([])
  api.categories.listIncludingHidden.mockResolvedValue([])
  api.categoryGroups.list.mockResolvedValue([])
  api.accounts.list.mockResolvedValue([])
  api.recurring.list.mockResolvedValue([])
  api.payees.list.mockResolvedValue([])
  api.admin.accountingMode.mockResolvedValue(false)
  api.groups.list.mockResolvedValue([])
  api.reconciliation.suggestions.mockResolvedValue([])
  api.currencies.list.mockResolvedValue([])
  api.settings.attachments.mockResolvedValue(false)
})

describe('installments filter (ADR 0115)', () => {
  it('asks the server for installments only when the URL says so, and shows it as a chip', async () => {
    renderWithProviders(<TransactionsPage />, { route: '/transactions?installments=only', path: '/transactions' })

    expect(await screen.findByText('Notebook')).toBeInTheDocument()
    expect(screen.queryByText('Bakery')).not.toBeInTheDocument()
    expect(api.transactions.list.mock.calls.some(([params]) => params.installments === 'only')).toBe(true)
    expect(screen.getByText(t('dashboard.installmentsFilter.only'))).toBeInTheDocument()
  })

  it('leaves installments out from the filter menu', async () => {
    const { user } = renderWithProviders(<TransactionsPage />, { route: '/transactions', path: '/transactions' })
    await screen.findByText('Notebook')

    await user.click(screen.getByRole('button', { name: 'Filters' }))
    // The phone and desktop groups are both in the document; the phone one comes first.
    await user.click(screen.getAllByRole('menuitem', { name: t('transactions.installmentsFilter') })[0])
    await user.click((await screen.findAllByRole('menuitem', { name: t('dashboard.installmentsFilter.without') }))[0])

    await waitFor(() => expect(screen.queryByText('Notebook')).not.toBeInTheDocument())
    expect(screen.getByText('Bakery')).toBeInTheDocument()
  })
})
