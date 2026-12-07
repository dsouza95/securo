import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'
import type { BudgetPace } from '@/types'

const TONE: Record<BudgetPace, string> = {
  on_track: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300',
  ahead: 'bg-amber-100 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300',
  will_exceed: 'bg-amber-100 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300',
  over: 'bg-rose-100 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300',
}

/** The figures behind a verdict, already formatted (and masked in privacy mode). */
export interface BudgetPaceFigures {
  spent: string
  expected: string
  /** Where the month ends at this pace; absent once the month is over. */
  atPace?: string | null
}

/**
 * Where a budget stands for the month (ADR 0055): on track, ahead of a steady
 * pace, going over with what is known to come, or over already. With its
 * figures, they show in the app's tooltip on hover, focus and tap.
 */
export function BudgetPaceBadge({ pace, figures, className }: { pace: BudgetPace; figures?: BudgetPaceFigures; className?: string }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const label = t(`budgets.pace.${pace}`)
  const tone = cn('inline-flex shrink-0 items-center rounded-full px-1.5 py-0.5 text-[10px] font-semibold leading-none', TONE[pace], className)
  if (!figures) return <span className={tone}>{label}</span>
  const rows: [string, string][] = [
    [t('budgets.pace.spent'), figures.spent],
    [t('budgets.pace.expected'), figures.expected],
    ...(figures.atPace ? [[t('budgets.pace.atPace'), figures.atPace] as [string, string]] : []),
  ]
  return (
    <TooltipProvider delayDuration={0}>
      <Tooltip open={open} onOpenChange={setOpen}>
        <TooltipTrigger asChild>
          <button
            type="button"
            aria-label={`${label}: ${rows.map(([name, value]) => `${name} ${value}`).join(', ')}`}
            className={cn(tone, 'outline-none focus-visible:ring-2 focus-visible:ring-ring')}
            onClick={(event) => {
              // Radix closes a tooltip on a click, and a tap is how a phone asks
              // for it; the row underneath opens its transactions on a click.
              event.preventDefault()
              event.stopPropagation()
              setOpen(true)
            }}
          >
            {label}
          </button>
        </TooltipTrigger>
        <TooltipContent side="top">
          <dl className="grid grid-cols-[auto_auto] gap-x-3 gap-y-0.5">
            {rows.map(([name, value]) => (
              <div key={name} className="contents">
                <dt className="opacity-70">{name}</dt>
                <dd className="text-end font-medium tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  )
}
