import { AlertTriangle, CheckCircle2, HelpCircle, XCircle } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { ReviewFindingStatus } from '@/types/api'

const STATUS_META: Record<
  ReviewFindingStatus,
  { label: string; className: string; icon: typeof CheckCircle2 }
> = {
  PASS: {
    label: 'PASS',
    className: 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800',
    icon: CheckCircle2,
  },
  FAIL: {
    label: 'FAIL',
    className: 'bg-red-50 text-red-800 border-red-200 dark:bg-red-950/60 dark:text-red-300 dark:border-red-800',
    icon: XCircle,
  },
  DOUBLE_CHECK: {
    label: 'DOUBLE-CHECK',
    className: 'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800',
    icon: AlertTriangle,
  },
  NOT_CHECKED: {
    label: 'NOT CHECKED',
    className: 'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700',
    icon: HelpCircle,
  },
}

export function StatusBadge({
  status,
  compact = false,
  className,
}: {
  status: ReviewFindingStatus | string
  compact?: boolean
  className?: string
}) {
  const meta = STATUS_META[status as ReviewFindingStatus] ?? STATUS_META.NOT_CHECKED
  const Icon = meta.icon
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded border font-medium whitespace-nowrap',
        compact ? 'px-1.5 py-0.5 text-[11px]' : 'px-2 py-0.5 text-xs',
        meta.className,
        className,
      )}
    >
      <Icon className={compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} />
      {meta.label}
    </span>
  )
}

export function SeverityBadge({ severity }: { severity: string }) {
  const s = (severity || 'Info').toLowerCase()
  const cls =
    s === 'critical'
      ? 'bg-red-100 text-red-900 border-red-300 dark:bg-red-950 dark:text-red-200 dark:border-red-800'
      : s === 'major'
        ? 'bg-orange-50 text-orange-800 border-orange-200 dark:bg-orange-950 dark:text-orange-300 dark:border-orange-800'
        : s === 'minor'
          ? 'bg-sky-50 text-sky-800 border-sky-200 dark:bg-sky-950 dark:text-sky-300 dark:border-sky-800'
          : 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700'
  return (
    <span className={cn('inline-flex items-center rounded border px-1.5 py-0.5 text-[11px] font-medium', cls)}>
      {severity || 'Info'}
    </span>
  )
}
