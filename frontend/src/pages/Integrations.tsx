import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, Chip, EmptyState, Skeleton, age } from '../components/ui'
import { api } from '../lib/api'
import type { Channel } from '../lib/types'

const DEFAULT_FORM = {
  type: 'woocommerce',
  name: '',
  base_url: '',
  consumer_key: '',
  consumer_secret: '',
  auth_header: '',
  endpoint_url: '',
}

export default function Integrations() {
  const queryClient = useQueryClient()
  const channels = useQuery({ queryKey: ['channels'], queryFn: () => api.channels() })
  const keys = useQuery({ queryKey: ['api-keys'], queryFn: () => api.apiKeys() })
  const [form, setForm] = useState(DEFAULT_FORM)
  const [showForm, setShowForm] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [newKey, setNewKey] = useState<string | null>(null)
  const [keyName, setKeyName] = useState('')

  const createChannel = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = { type: form.type, name: form.name }
      if (form.type === 'woocommerce') {
        body.config = {
          base_url: form.base_url.trim(),
          consumer_key: form.consumer_key.trim(),
          consumer_secret: form.consumer_secret.trim(),
        }
      } else {
        const url = form.endpoint_url.trim()
        body.config = url
          ? { webhook_url: url, webhook_secret: form.auth_header.trim() }
          : {}
      }
      return api.createChannel(body)
    },
    onSuccess: () => {
      setShowForm(false)
      setForm(DEFAULT_FORM)
      setNotice('Channel created. Secrets are stored encrypted.')
      void queryClient.invalidateQueries({ queryKey: ['channels'] })
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : 'Could not create channel'),
  })

  const updateChannel = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) =>
      api.updateChannel(id, body),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['channels'] }),
  })

  const testChannel = useMutation({
    mutationFn: (id: string) => api.testChannel(id),
    onSuccess: (result) => setNotice(result.ok ? 'Connection is OK.' : `Connection failed: ${result.detail}`),
    onError: (error) => setNotice(error instanceof Error ? error.message : 'Test failed'),
  })

  const createKey = useMutation({
    mutationFn: () => api.createApiKey(keyName || 'Ingest key'),
    onSuccess: (result) => {
      setNewKey(result.api_key)
      setKeyName('')
      void queryClient.invalidateQueries({ queryKey: ['api-keys'] })
    },
  })

  const revokeKey = useMutation({
    mutationFn: (id: string) => api.revokeApiKey(id),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['api-keys'] }),
  })

  return (
    <div className="space-y-4">
      {notice && <p className="rounded bg-slate-100 px-3 py-2 text-sm text-slate-700">{notice}</p>}

      <Card
        title="Store channels"
        actions={
          <Button variant="secondary" onClick={() => setShowForm((value) => !value)}>
            {showForm ? 'Cancel' : 'Add channel'}
          </Button>
        }
      >
        {showForm && (
          <div className="mb-4 grid gap-2 rounded-md bg-slate-50 p-3 text-sm sm:grid-cols-2">
            <label>
              Type
              <select
                className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1"
                value={form.type}
                onChange={(event) => setForm({ ...form, type: event.target.value })}
              >
                <option value="woocommerce">WooCommerce</option>
                <option value="generic_api">Generic API</option>
              </select>
            </label>
            <label>
              Name
              <input
                className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1"
                value={form.name}
                onChange={(event) => setForm({ ...form, name: event.target.value })}
              />
            </label>
            {form.type === 'woocommerce' ? (
              <>
                <label>
                  Store URL
                  <input
                    className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1"
                    placeholder="http://localhost:8080"
                    value={form.base_url}
                    onChange={(event) => setForm({ ...form, base_url: event.target.value })}
                  />
                </label>
                <label>
                  Consumer key
                  <input
                    className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 font-mono text-xs"
                    placeholder="ck_..."
                    value={form.consumer_key}
                    onChange={(event) => setForm({ ...form, consumer_key: event.target.value })}
                  />
                </label>
                <label>
                  Consumer secret
                  <input
                    type="password"
                    className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 font-mono text-xs"
                    value={form.consumer_secret}
                    onChange={(event) => setForm({ ...form, consumer_secret: event.target.value })}
                  />
                </label>
              </>
            ) : (
              <>
                <label>
                  Webhook URL (optional)
                  <input
                    className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1"
                    placeholder="https://..."
                    value={form.endpoint_url}
                    onChange={(event) => setForm({ ...form, endpoint_url: event.target.value })}
                  />
                </label>
                <label>
                  Webhook secret (required with URL)
                  <input
                    type="password"
                    className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 font-mono text-xs"
                    value={form.auth_header}
                    onChange={(event) => setForm({ ...form, auth_header: event.target.value })}
                  />
                </label>
              </>
            )}
            <div className="sm:col-span-2">
              <Button disabled={!form.name || createChannel.isPending} onClick={() => createChannel.mutate()}>
                Create channel
              </Button>
            </div>
          </div>
        )}

        {channels.isPending ? (
          <Skeleton rows={3} />
        ) : (channels.data?.items.length ?? 0) === 0 ? (
          <EmptyState text="No channels yet. Add your WooCommerce store to start." />
        ) : (
          <ul className="divide-y divide-slate-100 text-sm">
            {channels.data?.items.map((channel: Channel) => (
              <li key={channel.id} className="flex flex-wrap items-center gap-2 py-2">
                <span className="font-medium text-slate-800">{channel.name}</span>
                <Chip label={channel.type} />
                <Chip label={channel.status} />
                <span className="text-xs text-slate-500">
                  {channel.last_polled_at ? `polled ${age(channel.last_polled_at)} ago` : 'not polled yet'}
                </span>
                {channel.last_error && (
                  <span className="text-xs text-rose-600" title={channel.last_error}>
                    last error
                  </span>
                )}
                <div className="ml-auto flex gap-1">
                  <Button variant="secondary" onClick={() => testChannel.mutate(channel.id)}>
                    Test
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() =>
                      updateChannel.mutate({
                        id: channel.id,
                        body: { status: channel.status === 'active' ? 'paused' : 'active' },
                      })
                    }
                  >
                    {channel.status === 'active' ? 'Pause' : 'Resume'}
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="Ingest API keys">
        <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          <input
            className="w-48 rounded-md border border-slate-300 px-2 py-1"
            placeholder="Key name"
            value={keyName}
            onChange={(event) => setKeyName(event.target.value)}
          />
          <Button onClick={() => createKey.mutate()} disabled={createKey.isPending}>
            Create key
          </Button>
        </div>
        {newKey && (
          <div className="mb-3 rounded-md bg-amber-50 p-3 text-sm text-amber-900">
            <p className="font-medium">Copy this key now. It is shown one time.</p>
            <code className="mt-1 block break-all font-mono text-xs">{newKey}</code>
            <Button variant="secondary" className="mt-2" onClick={() => setNewKey(null)}>
              I saved it
            </Button>
          </div>
        )}
        {keys.isPending ? (
          <Skeleton rows={2} />
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="py-1">Name</th>
                <th className="py-1">Prefix</th>
                <th className="py-1">Created</th>
                <th className="py-1">Last used</th>
                <th />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {keys.data?.items.map((key) => (
                <tr key={key.id} className={key.revoked_at ? 'text-slate-400' : ''}>
                  <td className="py-1">{key.name}</td>
                  <td className="py-1 font-mono text-xs">{key.key_prefix}…</td>
                  <td className="py-1 text-xs">{new Date(key.created_at).toLocaleDateString()}</td>
                  <td className="py-1 text-xs">
                    {key.last_used_at ? `${age(key.last_used_at)} ago` : 'never'}
                  </td>
                  <td className="py-1 text-right">
                    {!key.revoked_at && (
                      <Button variant="ghost" onClick={() => revokeKey.mutate(key.id)}>
                        Revoke
                      </Button>
                    )}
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
