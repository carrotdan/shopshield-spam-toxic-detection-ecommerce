import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Button, Card, Chip, ErrorState } from '../components/ui'
import { api, downloadAudit, uploadAudit } from '../lib/api'
import type { AuditJob, AuditSummary } from '../lib/types'

function isSummary(summary: AuditJob['summary']): summary is AuditSummary {
  return Boolean(summary && 'by_decision' in summary)
}

export default function Audit() {
  const queryClient = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [jobId, setJobId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [seconds, setSeconds] = useState(10)

  const job = useQuery({
    queryKey: ['audit', jobId],
    queryFn: () => api.audit(jobId!),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status === 'queued' || status === 'processing' ? 1200 : false
    },
  })

  const upload = useMutation({
    mutationFn: (file: File) => uploadAudit(file),
    onSuccess: (created) => {
      setError(null)
      setJobId(created.id)
      void queryClient.invalidateQueries({ queryKey: ['audit'] })
    },
    onError: (cause) => setError(cause instanceof Error ? cause.message : 'Upload failed'),
  })

  const download = useMutation({
    mutationFn: async (id: string) => {
      const blob = await downloadAudit(id)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `audit_${id}.csv`
      link.click()
      URL.revokeObjectURL(url)
    },
    onError: (cause) => setError(cause instanceof Error ? cause.message : 'Download failed'),
  })

  function pick(files: FileList | null) {
    const file = files?.[0]
    if (!file) return
    if (!file.name.toLowerCase().endsWith('.csv')) {
      setError('Choose a .csv file.')
      return
    }
    upload.mutate(file)
  }

  const data = job.data
  const summary = data && isSummary(data.summary) ? data.summary : null
  const progress = data && data.total > 0 ? Math.round((data.processed / data.total) * 100) : 0
  const estimate = summary ? summary.auto_resolved * seconds : 0

  return (
    <div className="space-y-4">
      {error && <p className="rounded bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}

      <Card title="Scan a CSV">
        <div
          role="button"
          tabIndex={0}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(event) => {
            if (event.key === 'Enter' || event.key === ' ') inputRef.current?.click()
          }}
          onDragOver={(event) => {
            event.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault()
            setDragging(false)
            pick(event.dataTransfer.files)
          }}
          className={`flex flex-col items-center gap-1 rounded-lg border-2 border-dashed px-4 py-8 text-center text-sm ${
            dragging ? 'border-indigo-400 bg-indigo-50' : 'border-slate-300 bg-slate-50'
          }`}
        >
          <p className="font-medium text-slate-700">
            {upload.isPending ? 'Uploading...' : 'Drop a CSV here, or click to choose a file'}
          </p>
          <p className="text-xs text-slate-500">
            Required column: <code>text</code>. Optional: <code>rating</code>, <code>author</code>,{' '}
            <code>product</code>. Up to 20 000 rows and 10 MB.
          </p>
        </div>
        <input
          ref={inputRef}
          type="file"
          accept=".csv,text/csv"
          className="hidden"
          onChange={(event) => pick(event.target.files)}
        />
        <p className="mt-2 text-xs text-slate-500">
          The scan uses the same detection layers but writes no events and changes no reviews.
        </p>
      </Card>

      {jobId && job.isError && (
        <ErrorState message="Could not load this audit job." onRetry={() => job.refetch()} />
      )}

      {data && (
        <Card title={`Audit job ${data.status}`}>
          <div className="mb-2 flex flex-wrap items-center gap-2 text-sm text-slate-600">
            <span>{data.filename ?? 'upload.csv'}</span>
            <Chip label={data.status} />
            <span>
              {data.processed} of {data.total} rows
            </span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded bg-slate-100">
            <div
              className="h-2 bg-indigo-500 transition-all"
              style={{ width: `${Math.min(100, progress)}%` }}
            />
          </div>
          {data.status === 'failed' && (
            <p className="mt-2 text-sm text-rose-600">
              The job failed. Check the worker log and upload the file again.
            </p>
          )}
          {(data.status === 'queued' || data.status === 'processing') && (
            <p className="mt-2 text-xs text-slate-500">
              The worker processes rows in chunks. This page refreshes itself.
            </p>
          )}
        </Card>
      )}

      {summary && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {[
              ['Rows scanned', summary.total],
              ['Auto-resolved', summary.auto_resolved],
              ['Needs review', summary.by_decision.REVIEW ?? 0],
              ['Hidden', summary.by_decision.HIDE ?? 0],
            ].map(([label, value]) => (
              <div key={String(label)} className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
                <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
                <p className="mt-1 text-2xl font-semibold text-slate-800">{value}</p>
              </div>
            ))}
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="By layer">
              <table className="w-full text-sm">
                <tbody>
                  {Object.entries(summary.by_layer).map(([layer, value]) => (
                    <tr key={layer} className="border-b border-slate-100">
                      <td className="py-1 font-mono text-xs">{layer}</td>
                      <td className="py-1 text-right">{value}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
            <Card title="By label">
              {Object.keys(summary.by_label).length === 0 ? (
                <p className="py-4 text-sm text-slate-500">No labels assigned.</p>
              ) : (
                <table className="w-full text-sm">
                  <tbody>
                    {Object.entries(summary.by_label).map(([label, value]) => (
                      <tr key={label} className="border-b border-slate-100">
                        <td className="py-1 capitalize">{label}</td>
                        <td className="py-1 text-right">{value}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </div>

          <Card title={`Top ${summary.top_flagged.length} flagged rows`}>
            {summary.top_flagged.length === 0 ? (
              <p className="py-4 text-sm text-slate-500">Nothing was flagged.</p>
            ) : (
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="py-1">Row</th>
                    <th className="py-1">Text</th>
                    <th className="py-1">Decision</th>
                    <th className="py-1">Scores</th>
                    <th className="py-1">Reasons</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {summary.top_flagged.map((row) => (
                    <tr key={row.row_idx}>
                      <td className="py-1 text-xs text-slate-500">{row.row_idx + 1}</td>
                      <td className="max-w-sm py-1">
                        <p className="truncate" title={row.text}>
                          {row.text}
                        </p>
                      </td>
                      <td className="py-1">
                        <Chip label={row.decision} />
                      </td>
                      <td className="py-1 font-mono text-xs">
                        {(row.p_toxic ?? 0).toFixed(2)} / {(row.p_spam ?? 0).toFixed(2)}
                      </td>
                      <td className="py-1 font-mono text-xs text-slate-500">
                        {row.reasons.slice(0, 3).join(', ')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>

          <Card title="Estimated manual review time saved">
            <p className="text-sm text-slate-700">
              <strong>{summary.auto_resolved}</strong> rows resolved without a human ×{' '}
              <input
                type="number"
                min={1}
                max={120}
                value={seconds}
                onChange={(event) => setSeconds(Math.max(1, Number(event.target.value) || 10))}
                className="w-16 rounded-md border border-slate-300 px-2 py-0.5 text-sm"
              />{' '}
              seconds = <strong>{Math.round(estimate / 60)} min</strong>
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Assumption: {summary.manual_seconds_per_item} s per item (editable above). The
              estimate is not a measurement.
            </p>
            <Button
              className="mt-3"
              variant="secondary"
              disabled={download.isPending}
              onClick={() => download.mutate(data!.id)}
            >
              {download.isPending ? 'Preparing...' : 'Download results CSV'}
            </Button>
          </Card>
        </>
      )}
    </div>
  )
}
