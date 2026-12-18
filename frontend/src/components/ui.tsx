import type { ButtonHTMLAttributes, ReactNode } from 'react'

export function Button({
  variant = 'primary',
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'ghost' }) {
  const styles = {
    primary: 'bg-indigo-600 text-white hover:bg-indigo-700 disabled:bg-indigo-300',
    secondary: 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50',
    ghost: 'text-slate-600 hover:bg-slate-100',
  }[variant]
  return (
    <button
      {...props}
      className={`inline-flex items-center gap-1 rounded-md px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed ${styles} ${className}`}
    />
  )
}

const CHIP_STYLES: Record<string, string> = {
  HIDE: 'bg-rose-50 text-rose-700 ring-rose-200',
  REVIEW: 'bg-amber-50 text-amber-700 ring-amber-200',
  APPROVE: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  Toxic: 'bg-orange-50 text-orange-700 ring-orange-200',
  Spam: 'bg-fuchsia-50 text-fuchsia-700 ring-fuchsia-200',
  hidden: 'bg-slate-800 text-white ring-slate-800',
  visible: 'bg-slate-100 text-slate-600 ring-slate-200',
  ok: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  degraded: 'bg-rose-50 text-rose-700 ring-rose-200',
  pending: 'bg-amber-50 text-amber-700 ring-amber-200',
  active: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  paused: 'bg-slate-100 text-slate-600 ring-slate-200',
  error: 'bg-rose-50 text-rose-700 ring-rose-200',
}

export function Chip({ label, title }: { label: string; title?: string }) {
  const style = CHIP_STYLES[label] ?? 'bg-slate-100 text-slate-700 ring-slate-200'
  return (
    <span
      title={title}
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${style}`}
    >
      {label}
    </span>
  )
}

export function Card({
  title,
  children,
  actions,
}: {
  title?: string
  children: ReactNode
  actions?: ReactNode
}) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      {(title || actions) && (
        <header className="mb-3 flex items-center justify-between">
          {title && <h2 className="text-sm font-semibold text-slate-700">{title}</h2>}
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}

export function Drawer({
  open,
  onClose,
  children,
}: {
  open: boolean
  onClose: () => void
  children: ReactNode
}) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <button aria-label="Close details" className="flex-1 bg-slate-900/30" onClick={onClose} />
      <aside className="h-full w-full max-w-xl overflow-y-auto bg-white p-5 shadow-xl">{children}</aside>
    </div>
  )
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-2" aria-hidden="true">
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="h-10 animate-pulse rounded bg-slate-100" />
      ))}
    </div>
  )
}

export function EmptyState({ text }: { text: string }) {
  return <p className="py-8 text-center text-sm text-slate-500">{text}</p>
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center gap-2 py-8 text-sm text-slate-600">
      <p className="text-rose-600">{message}</p>
      {onRetry && (
        <Button variant="secondary" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  )
}

export function Slider({
  label,
  value,
  min,
  max,
  step = 0.01,
  onChange,
}: {
  label: string
  value: number
  min: number
  max: number
  step?: number
  onChange: (value: number) => void
}) {
  return (
    <label className="block text-sm text-slate-700">
      <span className="flex justify-between">
        <span>{label}</span>
        <span className="font-mono text-slate-500">{value.toFixed(2)}</span>
      </span>
      <input
        type="range"
        className="mt-1 w-full accent-indigo-600"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
      />
    </label>
  )
}

export function Stars({ rating }: { rating: number | null }) {
  if (rating === null) return <span className="text-xs text-slate-400">no rating</span>
  return (
    <span className="text-xs text-amber-500" title={`${rating} of 5`}>
      {'★'.repeat(rating)}
      <span className="text-slate-300">{'★'.repeat(Math.max(0, 5 - rating))}</span>
    </span>
  )
}

export function age(iso: string): string {
  const minutes = Math.floor((Date.now() - new Date(iso).getTime()) / 60000)
  if (minutes < 1) return 'now'
  if (minutes < 60) return `${minutes}m`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h`
  return `${Math.floor(hours / 24)}d`
}

export function formatPct(value: number): string {
  return `${(value * 100).toFixed(1)}%`
}

export function plainText(text: string | null | undefined): string {
  if (!text) return '(no text)'
  if (!text.includes('<')) return text
  const doc = new DOMParser().parseFromString(text, 'text/html')
  return (doc.body.textContent ?? text).replace(/\s+/g, ' ').trim() || '(no text)'
}
