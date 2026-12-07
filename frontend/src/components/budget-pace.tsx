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

/**
 * Where a budget stands for the month (ADR 0055): on track, ahead of a steady
 * pace, going over with what is known to come, or over already. With a
 * `detail`, it shows in the app's tooltip on hover, focus and tap.
 */
export function BudgetPaceBadge({ pace, detail, className }: { pace: BudgetPace; detail?: string; className?: string }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const label = t(`budgets.pace.${pace}`)
  const tone = cn('inline-flex shrink-0 items-center rounded-full px-1.5 py-0.5 text-[10px] font-semibold leading-none', TONE[pace], className)
  if (!detail) return <span className={tone}>{label}</span>
  return (
    <TooltipProvider delayDuration={0}>
      <Tooltip open={open} onOpenChange={setOpen}>
        <TooltipTrigger asChild>
          <button
            type="button"
            aria-label={`${label}: ${detail}`}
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
          <span className="font-medium">{label}</span>
          <span className="ms-2 tabular-nums">{detail}</span>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  )
}
