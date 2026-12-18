import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Button, Card, Chip, EmptyState, ErrorState, Skeleton, age, plainText } from '../components/ui'
import { api } from '../lib/api'
import { LAYER_LABEL } from '../lib/reasons'
import type { EventItem } from '../lib/types'

const FILTERS = ['decision', 'label', 'layer', 'review_state', 'visibility', 'q'] as const
type FilterKey = (typeof FILTERS)[number]

const DECISIONS = ['', 'APPROVE', 'REVIEW', 'HIDE']
const LABELS = ['', 'toxic', 'spam']

export default function Events() {
  const [filters, setFilters] = useState<Record<FilterKey, string>>({
    decision: '',
    label: '',
    layer: '',
    review_state: '',
    visibility: '',
    q: '',
  })
  const [cursors, setCursors] = useState<(string | null)[]>([null])
  const [selected, setSelected] = useState<EventItem | null>(null)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState<string | null>(null)

  const cursor = cursors[cursors.length - 1]
  const queryString = useMemo(() => {
    const params = new URLSearchParams()
    Object.entries(filters).forEach(([key, value]) => {
      if (value) params.set(key, value)
    })
    params.set('limit', '50')
    if (cursor) params.set('cursor', cursor)
    return params.toString()
  }, [filters, cursor])

  const events = useQuery({
    queryKey: ['events', queryString],
    queryFn: () => api.events(queryString),
    placeholderData: keepPreviousData,
  })

  function setFilter(key: FilterKey, value: string) {
    setFilters((current) => ({ ...current, [key]: value }))
    setCursors([null])
  }

  async function exportCsv() {
    setExporting(true)
    setExportError(null)
    try {
      // Follow the current filter from the first page, up to 5 000 rows (docs/07).
      const rows: EventItem[] = []
      let next: string | null = null
      do {
        const params = new URLSearchParams()
        Object.entries(filters).forEach(([key, value]) => {
          if (value) params.set(key, value)
        })
        params.set('limit', '100')
        if (next) params.set('cursor', next)
        const page = await api.events(params.toString())
        rows.push(...page.items)
        next = page.next_cursor
      } while (next && rows.length < 5000)

      const header = ['received_at', 'external_id', 'product', 'rating', 'decision', 'labels', 'layer', 'visibility']
      const body = rows.map((item) =>
        [
          item.received_at,
          item.external_id,
          item.product.name ?? '',
          item.rating ?? '',
          item.decision?.decision ?? '',
          item.decision?.labels.join('|') ?? '',
          item.decision?.layer ?? '',
          item.visibility,
        ]
          .map((value) => `"${String(value).replaceAll('"', '""')}"`)
          .join(','),
      )
      const blob = new Blob([[header.join(','), ...body].join('\n')], { type: 'text/csv' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = 'decisions.csv'
      link.click()
      URL.revokeObjectURL(url)
    } catch (error) {
      setExportError(error instanceof Error ? error.message : 'Export failed')
    } finally {
      setExporting(false)
    }
  }

  const selectClass =
    'rounded-md border border-slate-300 bg-white px-2 py-1 text-sm text-slate-700 focus:border-indigo-500 focus:outline-none'

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="search"
            placeholder="Search text"
            value={filters.q}
            onChange={(event) => setFilter('q', event.target.value)}
            className="w-48 rounded-md border border-slate-300 px-2 py-1 text-sm focus:border-indigo-500 focus:outline-none"
          />
          <select className={selectClass} value={filters.decision} onChange={(event) => setFilter('decision', event.target.value)}>
            {DECISIONS.map((value) => (
              <option key={value} value={value}>
                {value || 'Any decision'}
              </option>
            ))}
          </select>
          <select className={selectClass} value={filters.label} onChange={(event) => setFilter('label', event.target.value)}>
            {LABELS.map((value) => (
              <option key={value} value={value}>
                {value || 'Any label'}
              </option>
            ))}
          </select>
          <select className={selectClass} value={filters.layer} onChange={(event) => setFilter('layer', event.target.value)}>
            <option value="">Any layer</option>
            {Object.entries(LAYER_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
          <select className={selectClass} value={filters.review_state} onChange={(event) => setFilter('review_state', event.target.value)}>
            {['', 'none', 'pending', 'resolved'].map((value) => (
              <option key={value} value={value}>
                {value ? `review: ${value}` : 'Any review state'}
              </option>
            ))}
          </select>
          <select className={selectClass} value={filters.visibility} onChange={(event) => setFilter('visibility', event.target.value)}>
            {['', 'visible', 'hidden'].map((value) => (
              <option key={value} value={value}>
                {value || 'Any visibility'}
              </option>
            ))}
          </select>
          <Button
            variant="secondary"
            disabled={exporting}
            onClick={() => void exportCsv()}
            className="ml-auto"
          >
            {exporting ? 'Exporting…' : 'Export CSV (up to 5 000 rows)'}
          </Button>
        </div>
        {exportError && <p className="mt-2 text-sm text-rose-600">{exportError}</p>}
      </Card>

      {events.isPending ? (
        <Skeleton rows={8} />
      ) : events.isError ? (
        <ErrorState message="Could not load decisions." onRetry={() => events.refetch()} />
      ) : (events.data?.items.length ?? 0) === 0 ? (
        <EmptyState text="No events match these filters." />
      ) : (
        <Card>
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="py-2">When</th>
                <th className="py-2">Product / text</th>
                <th className="py-2">Decision</th>
                <th className="py-2">Layer</th>
                <th className="py-2">Visibility</th>
                <th className="py-2">Review</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {events.data?.items.map((item) => (
                <tr
                  key={item.id}
                  className="cursor-pointer hover:bg-slate-50"
                  onClick={() => setSelected(item)}
                >
                  <td className="py-2 text-xs text-slate-500">{age(item.received_at)} ago</td>
                  <td className="max-w-md py-2">
                    <p className="truncate font-medium text-slate-700">
                      {item.product.name ?? 'Unknown product'}
                    </p>
                    <p className="truncate text-xs text-slate-500">{plainText(item.text)}</p>
                  </td>
                  <td className="py-2">
                    {item.decision ? (
                      <span className="flex gap-1">
                        <Chip label={item.decision.decision} />
                        {item.decision.labels.map((label) => (
                          <Chip key={label} label={label === 'toxic' ? 'Toxic' : 'Spam'} />
                        ))}
                      </span>
                    ) : (
                      '-'
                    )}
                  </td>
                  <td className="py-2 text-xs text-slate-600">
                    {item.decision ? (LAYER_LABEL[item.decision.layer] ?? item.decision.layer) : '-'}
                  </td>
                  <td className="py-2">
                    <Chip label={item.visibility} />
                  </td>
                  <td className="py-2 text-xs text-slate-600">{item.review_state}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <div className="flex items-center justify-between text-sm">
        <Button
          variant="secondary"
          disabled={cursors.length === 1}
          onClick={() => setCursors((current) => current.slice(0, -1))}
        >
          Previous
        </Button>
        <span className="text-xs text-slate-500">Page {cursors.length}</span>
        <Button
          variant="secondary"
          disabled={!events.data?.next_cursor}
          onClick={() => {
            const next = events.data?.next_cursor
            if (next) setCursors((current) => [...current, next])
          }}
        >
          Next
        </Button>
      </div>

      {selected && (
        <div className="fixed inset-0 z-40 flex justify-end">
          <button aria-label="Close" className="flex-1 bg-slate-900/30" onClick={() => setSelected(null)} />
          <aside className="h-full w-full max-w-xl overflow-y-auto bg-white p-5 shadow-xl">
            <div className="mb-3 flex items-start justify-between">
              <div>
                <h2 className="text-base font-semibold text-slate-800">
                  {selected.product.name ?? 'Unknown product'}
                </h2>
                <p className="text-xs text-slate-500">
                  {selected.author_display ?? 'Guest'} · #{selected.external_id}
                </p>
              </div>
              <Button variant="ghost" onClick={() => setSelected(null)}>
                Close
              </Button>
            </div>
            <p className="mb-4 whitespace-pre-wrap rounded bg-slate-50 p-3 text-sm text-slate-800">
              {plainText(selected.text)}
            </p>
            <h3 className="mb-1 text-sm font-semibold text-slate-700">Reasons</h3>
            <ul className="space-y-1 text-sm text-slate-700">
              {(selected.decision?.reasons ?? []).map((reason, index) => (
                <li key={`${reason.code}-${index}`} className="flex justify-between">
                  <span>
                    <Chip label={reason.severity} /> <span className="ml-1">{reason.detail}</span>
                  </span>
                  <span className="font-mono text-xs text-slate-400">{reason.code}</span>
                </li>
              ))}
              {(selected.decision?.reasons ?? []).length === 0 && (
                <li className="text-slate-500">No reasons recorded.</li>
              )}
            </ul>
          </aside>
        </div>
      )}
    </div>
  )
}
