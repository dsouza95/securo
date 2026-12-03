import { expect, it } from 'vitest'

import { installmentsParam, parseInstallmentScope } from '@/lib/installment-scope'

it('reads the scope from the URL, every row for anything else', () => {
  expect(parseInstallmentScope('without')).toBe('without')
  expect(parseInstallmentScope('only')).toBe('only')
  expect(parseInstallmentScope(null)).toBe('all')
  expect(parseInstallmentScope('some')).toBe('all')
})

it('sends the parameter only when it narrows', () => {
  expect(installmentsParam('all')).toEqual({})
  expect(installmentsParam(undefined)).toEqual({})
  expect(installmentsParam('only')).toEqual({ installments: 'only' })
})
