/**
 * The dashboard's installments filter (ADR 0054): every row, the rows that are
 * not an installment of a purchase, or only those that are. It narrows what
 * adds up spending and income; balances always count every row.
 */
export type InstallmentScope = 'all' | 'without' | 'only'

export const INSTALLMENT_SCOPES: readonly InstallmentScope[] = ['all', 'without', 'only']

/** The scope a URL asks for; anything else is every row. */
export function parseInstallmentScope(value: string | null | undefined): InstallmentScope {
  return value === 'without' || value === 'only' ? value : 'all'
}

/** The query parameter for a request: none for every row, so those requests stay as they were. */
export function installmentsParam(scope: InstallmentScope | undefined): { installments?: InstallmentScope } {
  return scope && scope !== 'all' ? { installments: scope } : {}
}
