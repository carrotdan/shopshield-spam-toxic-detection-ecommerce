import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, Chip, ErrorState } from '../components/ui'
import { api } from '../lib/api'
import { LAYER_LABEL, reasonText } from '../lib/reasons'

const STEPS = ['Received', 'Normalised', 'Memory', 'Rules', 'Duplicate / burst', 'Model', 'Policy']

export default function Playground() {
  const [text, setText] = useState('')
  const [rating, setRating] = useState<string>('')

  const dryRun = useMutation({
    mutationFn: () => api.dryRun(text, rating ? Number(rating) : null),
  })

  const result = dryRun.data
  const reached = result ? STEPS.indexOf(result.trace.decision === 'HIDE' ? 'Policy' : 'Policy') : -1
  const layerIndex: Record<string, number> = {
    l0_empty: 1,
    l1_memory: 2,
    l1_rules: 3,
    l1_5_dedup: 4,
    l2_model: 5,
  }
  const stoppedAt = result ? (layerIndex[result.layer] ?? reached) : -1

  return (
    <div className="space-y-4">
      <Card title="Dry run">
        <textarea
          className="h-28 w-full rounded-md border border-slate-300 p-2 text-sm focus:border-indigo-500 focus:outline-none"
          placeholder="Paste a review text"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <div className="mt-2 flex items-center gap-2 text-sm">
          <label className="flex items-center gap-1 text-slate-700">
            Rating
            <input
              type="number"
              min={1}
              max={5}
              value={rating}
              onChange={(event) => setRating(event.target.value)}
              className="w-16 rounded-md border border-slate-300 px-2 py-1"
            />
          </label>
          <Button disabled={!text.trim() || dryRun.isPending} onClick={() => dryRun.mutate()}>
            {dryRun.isPending ? 'Running...' : 'Run'}
          </Button>
          <span className="text-xs text-slate-500">Nothing is written to the store.</span>
        </div>
        {dryRun.isError && <ErrorState message={dryRun.error instanceof Error ? dryRun.error.message : 'Dry run failed'} />}
      </Card>

      {result && (
        <>
          <Card title="Pipeline">
            <ol className="flex flex-wrap gap-1 text-xs">
              {STEPS.map((step, index) => {
                const state =
                  stoppedAt >= 0 && index > stoppedAt
                    ? 'bg-slate-50 text-slate-400'
                    : index === stoppedAt
                      ? 'bg-indigo-600 text-white'
                      : 'bg-emerald-50 text-emerald-700'
                return (
                  <li key={step} className={`rounded px-2 py-1 ${state}`}>
                    {index + 1}. {step}
                  </li>
                )
              })}
            </ol>
            <p className="mt-2 text-sm text-slate-700">
              Stopped at <strong>{LAYER_LABEL[result.layer] ?? result.layer}</strong> with{' '}
              <Chip label={result.decision} />
              {result.labels.map((label) => (
                <span key={label} className="ml-1">
                  <Chip label={label === 'toxic' ? 'Toxic' : 'Spam'} />
                </span>
              ))}
            </p>
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Scores and thresholds">
              <table className="w-full text-sm">
                <tbody>
                  {(['toxic', 'spam'] as const).map((key) => (
                    <tr key={key}>
                      <td className="py-1 capitalize">{key}</td>
                      <td className="py-1 font-mono">
                        {(result[key === 'toxic' ? 'p_toxic' : 'p_spam'] ?? 0).toFixed(3)}
                      </td>
                      <td className="py-1 text-xs text-slate-500">
                        review {result.trace.thresholds?.[key]?.review ?? '-'} / hide{' '}
                        {result.trace.thresholds?.[key]?.hide ?? '-'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <h3 className="mt-3 mb-1 text-xs uppercase tracking-wide text-slate-400">
                Evidence
              </h3>
              <ul className="grid grid-cols-2 gap-1 text-xs text-slate-700">
                {Object.entries(result.trace.evidence ?? {}).map(([key, value]) => (
                  <li key={key} className={value ? 'text-slate-800' : 'text-slate-400'}>
                    {value ? '✓' : '✗'} {key}
                  </li>
                ))}
              </ul>
            </Card>

            <Card title="Reasons">
              <ul className="space-y-1 text-sm">
                {result.reasons.map((reason, index) => (
                  <li key={`${reason.code}-${index}`} className="flex justify-between gap-2">
                    <span>
                      <Chip label={reason.severity} /> <span className="ml-1">{reasonText(reason.code)}</span>
                    </span>
                    <span className="font-mono text-xs text-slate-400">{reason.code}</span>
                  </li>
                ))}
              </ul>
              <dl className="mt-3 grid grid-cols-2 gap-2 text-xs text-slate-600">
                <div>
                  <dt className="text-slate-400">model_version</dt>
                  <dd>{result.trace.model_version ?? '-'}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">text_hash</dt>
                  <dd className="truncate font-mono">{result.trace.text_hash}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">norm_hash</dt>
                  <dd className="truncate font-mono">{result.trace.norm_hash}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">empty</dt>
                  <dd>{String(result.trace.is_empty)}</dd>
                </div>
              </dl>
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
