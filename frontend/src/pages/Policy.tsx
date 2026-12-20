import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Card, Chip, ErrorState, Skeleton } from '../components/ui'
import { api } from '../lib/api'
import type { Policy as PolicyShape, Rule } from '../lib/types'

export default function Policy() {
  const queryClient = useQueryClient()
  const policyQuery = useQuery({ queryKey: ['policy'], queryFn: () => api.policy() })
  const rulesQuery = useQuery({ queryKey: ['rules'], queryFn: () => api.rules() })

  const [draft, setDraft] = useState<PolicyShape | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [rule, setRule] = useState({
    kind: 'blacklist' as Rule['kind'],
    pattern: '',
    is_regex: false,
    action: 'hide' as 'review' | 'hide',
    label: 'spam' as 'toxic' | 'spam',
  })

  useEffect(() => {
    if (policyQuery.data) setDraft(policyQuery.data.policy)
  }, [policyQuery.data])

  const save = useMutation({
    mutationFn: (body: PolicyShape) => api.putPolicy(body),
    onSuccess: () => {
      setNotice('Policy saved. A new policy version is active.')
      void queryClient.invalidateQueries({ queryKey: ['policy'] })
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : 'Save failed'),
  })

  const preview = useMutation({
    mutationFn: (body: PolicyShape) => api.simulatePolicy(body),
    onError: (error) => setNotice(error instanceof Error ? error.message : 'Preview failed'),
  })

  const addRule = useMutation({
    mutationFn: () => api.createRule(rule),
    onSuccess: () => {
      setRule({ ...rule, pattern: '' })
      void queryClient.invalidateQueries({ queryKey: ['rules'] })
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : 'Rule rejected'),
  })

  const toggleRule = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      api.updateRule(id, { enabled }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['rules'] }),
  })

  const removeRule = useMutation({
    mutationFn: (id: string) => api.deleteRule(id),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['rules'] }),
  })

  if (policyQuery.isPending || !draft) return <Skeleton rows={6} />
  if (policyQuery.isError) {
    return <ErrorState message="Could not load policy." onRetry={() => policyQuery.refetch()} />
  }

  const sliders: { label: string; value: number; set: (value: number) => void }[] = [
    {
      label: 'Toxic review threshold',
      value: draft.toxic.review,
      set: (value) => setDraft({ ...draft, toxic: { ...draft.toxic, review: value } }),
    },
    {
      label: 'Toxic hide threshold',
      value: draft.toxic.hide,
      set: (value) => setDraft({ ...draft, toxic: { ...draft.toxic, hide: value } }),
    },
    {
      label: 'Spam review threshold',
      value: draft.spam.review,
      set: (value) => setDraft({ ...draft, spam: { ...draft.spam, review: value } }),
    },
    {
      label: 'Spam hide threshold',
      value: draft.spam.hide,
      set: (value) => setDraft({ ...draft, spam: { ...draft.spam, hide: value } }),
    },
  ]

  const guard = draft.protect_low_rating
  const guardValid =
    Number.isInteger(guard.max_rating) &&
    guard.max_rating >= 1 &&
    guard.max_rating <= 5 &&
    guard.toxic_hide_min >= 0.01 &&
    guard.toxic_hide_min <= 1
  const valid =
    draft.toxic.review <= draft.toxic.hide && draft.spam.review <= draft.spam.hide && guardValid

  return (
    <div className="space-y-4">
      {notice && <p className="rounded bg-slate-100 px-3 py-2 text-sm text-slate-700">{notice}</p>}

      <Card title={`Detection policy (version ${draft.version})`}>
        <div className="mb-3 flex flex-wrap items-center gap-3 text-sm">
          <label className="flex items-center gap-1">
            Mode
            <select
              className="rounded-md border border-slate-300 px-2 py-1"
              value={draft.mode}
              onChange={(event) => setDraft({ ...draft, mode: event.target.value as PolicyShape['mode'] })}
            >
              <option value="active">active</option>
              <option value="shadow">shadow (no store changes)</option>
              <option value="review_only">review only (never hide)</option>
            </select>
          </label>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          {sliders.map((slider) => (
            <label key={slider.label} className="block text-sm text-slate-700">
              <span className="flex justify-between">
                <span>{slider.label}</span>
                <span className="font-mono text-slate-500">{slider.value.toFixed(2)}</span>
              </span>
              <input
                type="range"
                min={0.5}
                max={0.999}
                step={0.01}
                value={slider.value}
                onChange={(event) => slider.set(Number(event.target.value))}
                className="mt-1 w-full accent-indigo-600"
              />
            </label>
          ))}
        </div>
        {!valid && (
          <p className="mt-2 text-sm text-rose-600">
            A review threshold must be lower than or equal to its hide threshold.
          </p>
        )}

        <div className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              className="h-4 w-4 accent-indigo-600"
              checked={draft.contact_info.enabled}
              onChange={(event) =>
                setDraft({ ...draft, contact_info: { enabled: event.target.checked } })
              }
            />
            Contact info is spam evidence
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              className="h-4 w-4 accent-indigo-600"
              checked={draft.near_duplicate.enabled}
              onChange={(event) =>
                setDraft({ ...draft, near_duplicate: { enabled: event.target.checked } })
              }
            />
            Near-duplicate spam detection
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              className="h-4 w-4 accent-indigo-600"
              checked={draft.burst.enabled}
              onChange={(event) =>
                setDraft({ ...draft, burst: { ...draft.burst, enabled: event.target.checked } })
              }
            />
            Burst detection
          </label>
        </div>

        <div className="mt-4 rounded-md border border-slate-200 p-3">
          <p className="text-sm font-medium text-slate-700">Low-rating guard</p>
          <p className="mt-1 text-xs text-slate-500">
            A HIDE that comes only from the toxic model is downgraded to REVIEW when the review
            rating is at or below the maximum rating and the toxic probability is below the
            minimum. Disable the guard to let the model hide low-rating reviews like any other
            review.
          </p>
          <div className="mt-3 grid gap-3 text-sm sm:grid-cols-3">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                className="h-4 w-4 accent-indigo-600"
                checked={guard.enabled}
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    protect_low_rating: { ...guard, enabled: event.target.checked },
                  })
                }
              />
              Low-rating guard enabled
            </label>
            <label className="flex items-center gap-2">
              Max rating
              <select
                className="rounded-md border border-slate-300 px-2 py-1"
                value={guard.max_rating}
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    protect_low_rating: { ...guard, max_rating: Number(event.target.value) },
                  })
                }
              >
                {[1, 2, 3, 4, 5].map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-2">
              Toxic hide minimum
              <input
                type="number"
                min={0.01}
                max={1}
                step={0.01}
                className="w-24 rounded-md border border-slate-300 px-2 py-1"
                value={guard.toxic_hide_min}
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    protect_low_rating: {
                      ...guard,
                      toxic_hide_min: Number(event.target.value),
                    },
                  })
                }
              />
            </label>
          </div>
          {!guardValid && (
            <p className="mt-2 text-sm text-rose-600">
              Max rating must be a whole number from 1 to 5 and toxic hide minimum must be between
              0.01 and 1.
            </p>
          )}
        </div>

        <div className="mt-4 flex gap-2">
          <Button disabled={!valid || save.isPending} onClick={() => save.mutate(draft)}>
            {save.isPending ? 'Saving...' : 'Save policy'}
          </Button>
          <Button
            variant="secondary"
            disabled={!valid || preview.isPending}
            onClick={() => preview.mutate(draft)}
          >
            {preview.isPending ? 'Previewing...' : 'Preview impact'}
          </Button>
          <Button
            variant="secondary"
            onClick={() => policyQuery.data && setDraft(policyQuery.data.policy)}
          >
            Reset
          </Button>
        </div>
        <p className="mt-2 text-xs text-slate-500">
          Changes apply to new events only. Preview rescoring does not save anything.
        </p>

        {preview.data && (
          <div className="mt-3 rounded-md border border-slate-200 p-3 text-sm">
            <p className="text-slate-700">
              Last {preview.data.items} decisions with this policy:{' '}
              {preview.data.counts.APPROVE ?? 0} approve, {preview.data.counts.REVIEW ?? 0} review,{' '}
              {preview.data.counts.HIDE ?? 0} hide.{' '}
              {preview.data.changed === 0
                ? ' No decision changes.'
                : ` ${preview.data.changed} decisions change.`}
            </p>
            {Object.entries(preview.data.flips).length > 0 && (
              <ul className="mt-1 text-xs text-slate-600">
                {Object.entries(preview.data.flips).map(([flip, count]) => (
                  <li key={flip}>
                    {flip.replace('->', ' to ')}: {count}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </Card>

      <Card title="Rules">
        <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          <select
            className="rounded-md border border-slate-300 px-2 py-1"
            value={rule.kind}
            onChange={(event) => setRule({ ...rule, kind: event.target.value as Rule['kind'] })}
          >
            <option value="blacklist">blacklist</option>
            <option value="whitelist_phone">whitelist phone</option>
            <option value="whitelist_domain">whitelist domain</option>
            <option value="whitelist_phrase">whitelist phrase</option>
          </select>
          <input
            className="w-64 rounded-md border border-slate-300 px-2 py-1"
            placeholder="Pattern"
            value={rule.pattern}
            onChange={(event) => setRule({ ...rule, pattern: event.target.value })}
          />
          <label className="flex items-center gap-1">
            <input
              type="checkbox"
              className="h-4 w-4 accent-indigo-600"
              checked={rule.is_regex}
              onChange={(event) => setRule({ ...rule, is_regex: event.target.checked })}
            />
            Regex
          </label>
          {rule.kind === 'blacklist' && (
            <>
              <select
                className="rounded-md border border-slate-300 px-2 py-1"
                value={rule.label}
                onChange={(event) => setRule({ ...rule, label: event.target.value as 'toxic' | 'spam' })}
              >
                <option value="spam">spam</option>
                <option value="toxic">toxic</option>
              </select>
              <select
                className="rounded-md border border-slate-300 px-2 py-1"
                value={rule.action}
                onChange={(event) => setRule({ ...rule, action: event.target.value as 'review' | 'hide' })}
              >
                <option value="hide">hide</option>
                <option value="review">review</option>
              </select>
            </>
          )}
          <Button disabled={!rule.pattern || addRule.isPending} onClick={() => addRule.mutate()}>
            Add rule
          </Button>
        </div>
        <p className="mb-3 text-xs text-slate-500">
          Blacklist patterns match whole words or phrases. A pattern with Vietnamese diacritics
          matches as typed (<span className="font-mono">cặc</span> hides “cặc”, not “các”); a
          pattern without diacritics matches accented and unaccented forms (
          <span className="font-mono">cac</span> hides “cặc”, “các” and “cac”). Regex rules run on
          both the folded and the accented text.
        </p>
        {rulesQuery.isPending ? (
          <Skeleton rows={3} />
        ) : (rulesQuery.data?.items.length ?? 0) === 0 ? (
          <p className="py-4 text-sm text-slate-500">No rules yet.</p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="py-1">Kind</th>
                <th className="py-1">Pattern</th>
                <th className="py-1">Effect</th>
                <th className="py-1">Enabled</th>
                <th />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rulesQuery.data?.items.map((item) => (
                <tr key={item.id}>
                  <td className="py-1">{item.kind}</td>
                  <td className="py-1 font-mono text-xs">
                    {item.pattern}
                    {item.is_regex && <Chip label="regex" />}
                  </td>
                  <td className="py-1 text-xs text-slate-600">
                    {item.action ? `${item.action} ${item.label ?? ''}` : 'exempt'}
                  </td>
                  <td className="py-1">
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-indigo-600"
                      checked={item.enabled}
                      onChange={(event) =>
                        toggleRule.mutate({ id: item.id, enabled: event.target.checked })
                      }
                    />
                  </td>
                  <td className="py-1 text-right">
                    <Button variant="ghost" onClick={() => removeRule.mutate(item.id)}>
                      Delete
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  )
}
