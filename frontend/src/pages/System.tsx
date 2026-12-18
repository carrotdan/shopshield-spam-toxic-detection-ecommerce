import { useQuery } from '@tanstack/react-query'
import { Card, Chip, ErrorState, Skeleton } from '../components/ui'
import { api } from '../lib/api'

export default function System() {
  const model = useQuery({ queryKey: ['model'], queryFn: () => api.model() })

  if (model.isPending) return <Skeleton rows={4} />
  if (model.isError) return <ErrorState message="Could not load runtime status." onRetry={() => model.refetch()} />

  const data = model.data
  return (
    <div className="space-y-4">
      <Card title="Runtime">
        <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <dt className="text-xs uppercase tracking-wide text-slate-400">Status</dt>
            <dd>
              <Chip label={data.status} />
              {data.reason && <span className="ml-2 text-xs text-slate-500">{data.reason}</span>}
            </dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide text-slate-400">Backend</dt>
            <dd className="font-mono text-xs">{data.backend}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide text-slate-400">Model version</dt>
            <dd className="font-mono text-xs">{data.version ?? 'not loaded'}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide text-slate-400">Device</dt>
            <dd>{data.device}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide text-slate-400">Max length</dt>
            <dd>{data.max_length} tokens</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide text-slate-400">Queue depth</dt>
            <dd className="text-lg font-semibold text-slate-800">{data.queue_depth}</dd>
          </div>
        </dl>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Active thresholds">
          <table className="w-full text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="py-1 text-left">Label</th>
                <th className="py-1 text-right">Review</th>
                <th className="py-1 text-right">Hide</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(data.thresholds ?? {}).map(([label, value]) => (
                <tr key={label}>
                  <td className="py-1 capitalize">{label}</td>
                  <td className="py-1 text-right font-mono text-xs">{value.review}</td>
                  <td className="py-1 text-right font-mono text-xs">{value.hide}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        <Card title="Failed store actions">
          {data.failed_actions === 0 ? (
            <p className="py-4 text-sm text-slate-500">No failed actions.</p>
          ) : (
            <div className="text-sm text-slate-700">
              <p className="mb-2">
                {data.failed_actions} action(s) reached the retry limit. Check the channel
                credentials, then retry from the store or contact support.
              </p>
              <p className="text-xs text-slate-500">
                The worker retries with backoff: 30s, 2m, 10m, 1h, 6h.
              </p>
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
