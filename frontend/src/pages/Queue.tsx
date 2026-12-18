import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  Button,
  Card,
  Chip,
  Drawer,
  EmptyState,
  ErrorState,
  Skeleton,
  plainText,
  Stars,
  age,
} from '../components/ui'
import { api } from '../lib/api'
import { reasonText } from '../lib/reasons'
import type { EventItem, Reason } from '../lib/types'

type Tab = 'review' | 'hidden'

const DECISION_TIP: Record<string, string> = {
  HIDE: 'Hidden on the store. Reversible.',
  REVIEW: 'Visible on the store until you decide.',
  APPROVE: 'Visible on the store.',
}

function ScoreBar({
  label,
  value,
  review,
  hide,
}: {
  label: string
  value: number | null
  review?: number
  hide?: number
}) {
  const pct = Math.round((value ?? 0) * 100)
  return (
    <div className="mb-2">
      <div className="mb-1 flex justify-between text-xs text-slate-500">
        <span>{label}</span>
        <span className="font-mono">{value === null ? '-' : value.toFixed(3)}</span>
      </div>
      <div className="relative h-2 rounded bg-slate-100">
        <div className="h-2 rounded bg-indigo-500" style={{ width: `${pct}%` }} />
        {review !== undefined && (
          <span
            className="absolute -top-1 h-4 w-px bg-amber-500"
            style={{ left: `${review * 100}%` }}
            title={`review ${review}`}
          />
        )}
        {hide !== undefined && (
          <span
            className="absolute -top-1 h-4 w-px bg-rose-600"
            style={{ left: `${hide * 100}%` }}
            title={`hide ${hide}`}
          />
        )}
      </div>
    </div>
  )
}

function ReasonList({ reasons }: { reasons: Reason[] }) {
  if (reasons.length === 0) return <p className="text-sm text-slate-500">No reasons recorded.</p>
  return (
    <ul className="space-y-1 text-sm">
      {reasons.map((reason, index) => (
        <li key={`${reason.code}-${index}`} className="flex items-start justify-between gap-3">
          <span>
            <Chip label={reason.severity} /> <span className="ml-1">{reasonText(reason.code)}</span>
          </span>
          <span className="font-mono text-xs text-slate-400">{reason.code}</span>
        </li>
      ))}
    </ul>
  )
}

type ExplainSpan = { start: number; end: number; word: string; label: string; drop: number }

function HighlightedText({ text, spans }: { text: string; spans: ExplainSpan[] }) {
  if (spans.length === 0) return <>{text}</>
  const sorted = [...spans].sort((a, b) => a.start - b.start)
  const parts: ReactNode[] = []
  let cursor = 0
  sorted.forEach((span) => {
    if (span.start < cursor) return
    parts.push(text.slice(cursor, span.start))
    parts.push(
      <mark
        key={span.start}
        className="rounded bg-amber-200/80 px-0.5"
        title={`Words that influenced the score (${span.label}, drop ${span.drop.toFixed(2)})`}
      >
        {text.slice(span.start, span.end)}
      </mark>,
    )
    cursor = span.end
  })
  parts.push(text.slice(cursor))
  return <>{parts}</>
}

export default function Queue() {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<Tab>('review')
  const [selected, setSelected] = useState<EventItem | null>(null)
  const [checked, setChecked] = useState<Set<string>>(new Set())
  const [labels, setLabels] = useState({ toxic: false, spam: false, legit: false })
  const [notice, setNotice] = useState<string | null>(null)

  const queue = useQuery({
    queryKey: ['queue', tab],
    queryFn: () => api.queue(tab),
  })
  const detail = useQuery({
    queryKey: ['event', selected?.id],
    queryFn: () => api.event(selected!.id),
    enabled: Boolean(selected),
  })

  const items = useMemo(() => queue.data?.items ?? [], [queue.data])

  const feedback = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'keep' | 'hide' | 'restore' | 'confirm' }) =>
      api.feedback(id, {
        action,
        human_toxic: labels.toxic,
        human_spam: labels.spam,
        neg_legit: labels.legit,
      }),
    onSuccess: () => {
      setSelected(null)
      setChecked(new Set())
      setNotice('Saved.')
      void queryClient.invalidateQueries({ queryKey: ['queue'] })
      void queryClient.invalidateQueries({ queryKey: ['overview'] })
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : 'Could not save'),
  })

  const bulk = useMutation({
    mutationFn: (action: 'keep' | 'hide') =>
      api.bulk({ event_ids: Array.from(checked), action }),
    onSuccess: (result) => {
      setChecked(new Set())
      setNotice(`Bulk ${result.count}: ${result.results.filter((item) => item.ok).length} done.`)
      void queryClient.invalidateQueries({ queryKey: ['queue'] })
    },
  })

  const open = useCallback((item: EventItem) => setSelected(item), [])

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement) return
      if (event.key === 'j' || event.key === 'ArrowDown') {
        const index = items.findIndex((item) => item.id === selected?.id)
        setSelected(items[Math.min(items.length - 1, index + 1)] ?? items[0] ?? null)
      }
      if (event.key === 'k' || event.key === 'ArrowUp') {
        const index = items.findIndex((item) => item.id === selected?.id)
        setSelected(items[Math.max(0, index - 1)] ?? null)
      }
      if (!selected) return
      if (event.key === 'h' || event.key === 'H') feedback.mutate({ id: selected.id, action: 'hide' })
      if (selected.visibility !== 'hidden') return
      if (event.key === 'r' || event.key === 'R') feedback.mutate({ id: selected.id, action: 'restore' })
      if (event.key === 'c' || event.key === 'C') feedback.mutate({ id: selected.id, action: 'confirm' })
      if (event.key === 'Enter') feedback.mutate({ id: selected.id, action: 'keep' })
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [items, selected, feedback])

  function toggle(id: string) {
    setChecked((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const decision = detail.data?.decision

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex gap-1 rounded-md bg-slate-100 p-1">
          {(['review', 'hidden'] as const).map((value) => (
            <button
              key={value}
              onClick={() => setTab(value)}
              className={`rounded px-3 py-1 text-sm ${
                tab === value ? 'bg-white font-medium text-slate-800 shadow-sm' : 'text-slate-600'
              }`}
            >
              {value === 'review' ? 'Needs review' : 'Auto-hidden'}
            </button>
          ))}
        </div>
        {checked.size > 0 && (
          <div className="flex items-center gap-2 text-sm">
            <span className="text-slate-600">{checked.size} selected</span>
            <Button variant="secondary" onClick={() => bulk.mutate('keep')}>
              Keep visible
            </Button>
            <Button onClick={() => bulk.mutate('hide')}>Hide</Button>
          </div>
        )}
      </div>

      {notice && <p className="rounded bg-slate-100 px-3 py-2 text-sm text-slate-700">{notice}</p>}

      {queue.isPending ? (
        <Skeleton rows={6} />
      ) : queue.isError ? (
        <ErrorState message="Could not load the queue." onRetry={() => queue.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          text={tab === 'review' ? 'Nothing needs review. Good work.' : 'No hidden reviews.'}
        />
      ) : (
        <Card>
          <ul className="divide-y divide-slate-100">
            {items.map((item) => (
              <li
                key={item.id}
                className={`flex cursor-pointer gap-3 py-3 ${selected?.id === item.id ? 'bg-indigo-50/60' : ''}`}
                onClick={() => open(item)}
              >
                <input
                  type="checkbox"
                  aria-label="Select item"
                  checked={checked.has(item.id)}
                  onChange={() => toggle(item.id)}
                  onClick={(event) => event.stopPropagation()}
                  className="mt-1 h-4 w-4 accent-indigo-600"
                />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                    <span className="font-medium text-slate-700">
                      {item.product.name ?? 'Unknown product'}
                    </span>
                    <Stars rating={item.rating} />
                    <span>{item.author_display ?? 'Guest'}</span>
                    <span>· {age(item.received_at)} ago</span>
                  </div>
                  <p className="line-clamp-2 text-sm text-slate-800">{plainText(item.text)}</p>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {item.decision && (
                      <span title={DECISION_TIP[item.decision.decision]}>
                        <Chip label={item.decision.decision} />
                      </span>
                    )}
                    {item.decision?.labels.map((label) => (
                      <Chip key={label} label={label === 'toxic' ? 'Toxic' : 'Spam'} />
                    ))}
                    <Chip label={item.visibility} />
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Drawer open={Boolean(selected)} onClose={() => setSelected(null)}>
        {!selected ? null : detail.isPending ? (
          <Skeleton rows={4} />
        ) : detail.isError ? (
          <ErrorState message="Could not load the item." onRetry={() => detail.refetch()} />
        ) : (
          <div className="space-y-4">
            <header>
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-800">
                  {detail.data.product.name ?? 'Unknown product'}
                </h2>
                <Button variant="ghost" onClick={() => setSelected(null)}>
                  Close
                </Button>
              </div>
              <p className="text-xs text-slate-500">
                {detail.data.author_display ?? 'Guest'} · <Stars rating={detail.data.rating} /> · review
                #{detail.data.external_id}
              </p>
            </header>

            <div className="rounded-md bg-slate-50 p-3">
              <p className="whitespace-pre-wrap text-sm text-slate-800">
                <HighlightedText
                  text={detail.data.model_text ?? plainText(detail.data.text)}
                  spans={decision?.explain ?? []}
                />
              </p>
              {(decision?.explain?.length ?? 0) > 0 && (
                <p className="mt-2 text-xs text-slate-500">
                  Words that influenced the score. They show model sensitivity, not truth.
                </p>
              )}
            </div>

            <div>
              <ScoreBar
                label="Toxic"
                value={decision?.p_toxic ?? null}
                review={decision?.thresholds?.toxic?.review}
                hide={decision?.thresholds?.toxic?.hide}
              />
              <ScoreBar
                label="Spam"
                value={decision?.p_spam ?? null}
                review={decision?.thresholds?.spam?.review}
                hide={decision?.thresholds?.spam?.hide}
              />
            </div>

            <div>
              <h3 className="mb-1 text-sm font-semibold text-slate-700">Reasons</h3>
              <ReasonList reasons={decision?.reasons ?? []} />
            </div>

            <dl className="grid grid-cols-2 gap-2 text-xs text-slate-600">
              <div>
                <dt className="text-slate-400">Layer</dt>
                <dd>{decision?.layer ?? '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400">Policy version</dt>
                <dd>{decision?.policy_version ?? '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400">Model</dt>
                <dd>{decision?.model_version ?? '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400">Latency</dt>
                <dd>{decision?.latency_ms ?? '-'} ms</dd>
              </div>
              <div>
                <dt className="text-slate-400">Visibility</dt>
                <dd>{detail.data.visibility}</dd>
              </div>
            </dl>

            <fieldset className="flex flex-wrap gap-3 text-sm text-slate-700">
              <legend className="mb-1 text-xs uppercase tracking-wide text-slate-400">
                Human labels (optional)
              </legend>
              {(
                [
                  ['toxic', 'Toxic'],
                  ['spam', 'Spam'],
                  ['legit', 'Legit negative review'],
                ] as const
              ).map(([key, label]) => (
                <label key={key} className="flex items-center gap-1">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-indigo-600"
                    checked={labels[key]}
                    onChange={(event) => setLabels({ ...labels, [key]: event.target.checked })}
                  />
                  {label}
                </label>
              ))}
            </fieldset>

            <div className="flex flex-wrap gap-2">
              <Button onClick={() => feedback.mutate({ id: detail.data.id, action: 'keep' })}>
                Keep visible (Enter)
              </Button>
              <Button variant="secondary" onClick={() => feedback.mutate({ id: detail.data.id, action: 'hide' })}>
                Hide (H)
              </Button>
              {detail.data.visibility === 'hidden' && (
                <>
                  <Button
                    variant="secondary"
                    onClick={() => feedback.mutate({ id: detail.data.id, action: 'restore' })}
                  >
                    Restore (R)
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() => feedback.mutate({ id: detail.data.id, action: 'confirm' })}
                  >
                    Confirm hide (C)
                  </Button>
                </>
              )}
            </div>
            {feedback.isError && (
              <p className="text-sm text-rose-600">
                {feedback.error instanceof Error ? feedback.error.message : 'Action failed'}
              </p>
            )}

            <div>
              <h3 className="mb-1 text-sm font-semibold text-slate-700">Decision history</h3>
              {decision ? (
                <p className="text-xs text-slate-500">
                  Latest: {decision.decision} at {new Date(decision.created_at).toLocaleString()}
                </p>
              ) : (
                <p className="text-xs text-slate-500">No decisions yet.</p>
              )}
            </div>
          </div>
        )}
      </Drawer>
    </div>
  )
}
