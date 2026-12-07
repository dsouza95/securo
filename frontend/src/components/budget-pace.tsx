import { useTranslation } from 'react-i18next'

import { cn } from '@/lib/utils'
import type { BudgetPace } from '@/types'

const TONE: Record<BudgetPace, string> = {
  on_track: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300',
  ahead: 'bg-amber-100 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300',
  will_exceed: 'bg-amber-100 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300',
  over: 'bg-rose-100 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300',
}

/**
 * Where a budget stands for the month (ADR 0055): on track, ahead of a steady
 * pace, going over with what is known to come, or over already.
 */
export function BudgetPaceBadge({ pace, detail, className }: { pace: BudgetPace; detail?: string; className?: string }) {
  const { t } = useTranslation()
  const label = t(`budgets.pace.${pace}`)
  return (
    <span
      className={cn('inline-flex shrink-0 items-center rounded-full px-1.5 py-0.5 text-[10px] font-semibold leading-none', TONE[pace], className)}
      title={detail}
      aria-label={detail ? `${label}: ${detail}` : label}
    >
      {label}
    </span>
  )
}
