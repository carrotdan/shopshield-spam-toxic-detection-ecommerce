import { useQuery } from '@tanstack/react-query'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Card, ErrorState, Skeleton, formatPct } from '../components/ui'
import { api } from '../lib/api'
import { LAYER_LABEL } from '../lib/reasons'

const DECISION_COLORS: Record<string, string> = {
  APPROVE: '#10b981',
  REVIEW: '#f59e0b',
  HIDE: '#f43f5e',
}

function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold text-slate-800">{value}</p>
      {hint && <p className="text-xs text-slate-400">{hint}</p>}
    </div>
  )
}

export default function Overview() {
  const overview = useQuery({ queryKey: ['overview'], queryFn: () => api.overview(7) })
  const layers = useQuery({ queryKey: ['layers'], queryFn: () => api.layers(7) })
  const model = useQuery({ queryKey: ['model'], queryFn: () => api.model() })

  if (overview.isPending || layers.isPending) return <Skeleton rows={5} />
  if (overview.isError) {
    return <ErrorState message="Could not load statistics." onRetry={() => overview.refetch()} />
  }

  const data = overview.data

  const days = Array.from(
    data.per_day
      .reduce((map, row) => {
        const entry = map.get(row.day) ?? { day: row.day, APPROVE: 0, REVIEW: 0, HIDE: 0 }
        entry[row.decision as 'APPROVE' | 'REVIEW' | 'HIDE'] = row.count
        map.set(row.day, entry)
        return map
      }, new Map<string, Record<string, number | string>>())
      .values(),
  )

  const layerRows = (layers.data?.rows ?? []).reduce<{ layer: string; label: string; count: number }[]>(
    (rows, row) => {
    const found = rows.find((item) => item.layer === row.layer)
    if (found) found.count += row.count
      else
        rows.push({ layer: row.layer, label: LAYER_LABEL[row.layer] ?? row.layer, count: row.count })
      return rows
    },
    [],
  )

  const failed = model.data?.failed_actions ?? 0
  const degraded = model.data?.status === 'degraded'

  return (
    <div className="space-y-4">
      {failed > 0 && (
        <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {failed} store action(s) failed. Open System for details.
        </p>
      )}
      {degraded && (
        <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
          The model is in degraded mode: decisions use rules and memory only.
        </p>
      )}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Kpi label="Decisions (7 days)" value={String(data.items)} />
        <Kpi label="Auto-hidden" value={String(data.auto_hidden)} hint="Hidden on the store" />
        <Kpi label="Needs review" value={String(data.needs_review)} />
        <Kpi
          label="Median latency"
          value={data.median_latency_ms === null ? '-' : `${data.median_latency_ms} ms`}
        />
        <Kpi
          label="Resolved before model"
          value={formatPct(data.share_before_model)}
          hint="Rules, memory, duplicate/burst"
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Decisions per day">
          {days.length === 0 ? (
            <p className="py-8 text-center text-sm text-slate-500">No decisions in this window.</p>
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={days}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="day" fontSize={11} />
                  <YAxis fontSize={11} allowDecimals={false} />
                  <Tooltip />
                  <Legend />
                  {(['APPROVE', 'REVIEW', 'HIDE'] as const).map((key) => (
                    <Bar key={key} dataKey={key} stackId="a" fill={DECISION_COLORS[key]} />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card title="Resolved by layer">
          {layerRows.length === 0 ? (
            <p className="py-8 text-center text-sm text-slate-500">No decisions yet.</p>
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={layerRows} layout="vertical" margin={{ left: 40 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" fontSize={11} allowDecimals={false} />
                  <YAxis type="category" dataKey="label" width={110} fontSize={11} />
                  <Tooltip />
                  <Bar dataKey="count">
                    {layerRows.map((row) => (
                      <Cell key={row.layer} fill={row.layer === 'l2_model' ? '#6366f1' : '#22d3ee'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
      </div>

      <Card title="Top reason codes">
        {data.top_reasons.length === 0 ? (
          <p className="py-4 text-sm text-slate-500">No reasons recorded.</p>
        ) : (
          <ul className="grid gap-1 text-sm text-slate-700 sm:grid-cols-2">
            {data.top_reasons.map((reason) => (
              <li key={reason.code} className="flex justify-between border-b border-slate-100 py-1">
                <span className="font-mono text-xs">{reason.code}</span>
                <span className="text-slate-500">{reason.count}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}
