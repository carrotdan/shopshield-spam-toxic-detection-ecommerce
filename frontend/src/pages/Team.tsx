import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, Chip, Skeleton } from '../components/ui'
import { useAuth } from '../lib/auth'
import { api } from '../lib/api'

export default function Team() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
  const queryClient = useQueryClient()
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.users() })
  const tenants = useQuery({ queryKey: ['tenants'], queryFn: () => api.tenants(), enabled: isAdmin })
  const [form, setForm] = useState({ email: '', password: '', role: 'moderator' })
  const [tenantForm, setTenantForm] = useState({ name: '', slug: '', owner_email: '', owner_password: '' })
  const [created, setCreated] = useState<string | null>(null)

  const addUser = useMutation({
    mutationFn: () => api.createUser(form),
    onSuccess: (created) => {
      setForm({ email: '', password: '', role: 'moderator' })
      setCreated(`User ${created.email} created. Share the password in a safe channel.`)
      void queryClient.invalidateQueries({ queryKey: ['users'] })
    },
    onError: (error) => setCreated(error instanceof Error ? error.message : 'Could not create user'),
  })

  const removeUser = useMutation({
    mutationFn: (id: string) => api.deleteUser(id),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['users'] }),
  })

  const addTenant = useMutation({
    mutationFn: () => api.createTenant(tenantForm),
    onSuccess: (tenant) => {
      setCreated(`Tenant ${tenant.name} created with owner ${tenant.owner.email}.`)
      setTenantForm({ name: '', slug: '', owner_email: '', owner_password: '' })
      void queryClient.invalidateQueries({ queryKey: ['tenants'] })
    },
    onError: (error) => setCreated(error instanceof Error ? error.message : 'Could not create tenant'),
  })

  return (
    <div className="space-y-4">
      {created && <p className="rounded bg-slate-100 px-3 py-2 text-sm text-slate-700">{created}</p>}

      <Card title="Team">
        <div className="mb-3 grid gap-2 text-sm sm:grid-cols-3">
          <input
            className="rounded-md border border-slate-300 px-2 py-1"
            placeholder="email"
            value={form.email}
            onChange={(event) => setForm({ ...form, email: event.target.value })}
          />
          <input
            type="password"
            className="rounded-md border border-slate-300 px-2 py-1"
            placeholder="password (min 12 chars)"
            value={form.password}
            onChange={(event) => setForm({ ...form, password: event.target.value })}
          />
          <div className="flex gap-2">
            <select
              className="flex-1 rounded-md border border-slate-300 px-2 py-1"
              value={form.role}
              onChange={(event) => setForm({ ...form, role: event.target.value })}
            >
              <option value="moderator">moderator</option>
              <option value="owner">owner</option>
            </select>
            <Button disabled={!form.email || addUser.isPending} onClick={() => addUser.mutate()}>
              Add
            </Button>
          </div>
        </div>

        {users.isPending ? (
          <Skeleton rows={3} />
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="py-1">Email</th>
                <th className="py-1">Role</th>
                <th className="py-1">Active</th>
                <th />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.data?.items.map((member) => (
                <tr key={member.id}>
                  <td className="py-1">{member.email}</td>
                  <td className="py-1">
                    <Chip label={member.role} />
                  </td>
                  <td className="py-1 text-xs">{member.is_active ? 'yes' : 'no'}</td>
                  <td className="py-1 text-right">
                    {member.id !== user?.id && (
                      <Button variant="ghost" onClick={() => removeUser.mutate(member.id)}>
                        Remove
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {isAdmin && (
        <Card title="Tenants">
          <div className="mb-3 grid gap-2 text-sm sm:grid-cols-4">
            <input
              className="rounded-md border border-slate-300 px-2 py-1"
              placeholder="name"
              value={tenantForm.name}
              onChange={(event) => setTenantForm({ ...tenantForm, name: event.target.value })}
            />
            <input
              className="rounded-md border border-slate-300 px-2 py-1"
              placeholder="slug"
              value={tenantForm.slug}
              onChange={(event) => setTenantForm({ ...tenantForm, slug: event.target.value })}
            />
            <input
              className="rounded-md border border-slate-300 px-2 py-1"
              placeholder="owner email"
              value={tenantForm.owner_email}
              onChange={(event) => setTenantForm({ ...tenantForm, owner_email: event.target.value })}
            />
            <div className="flex gap-2">
              <input
                type="password"
                className="min-w-0 flex-1 rounded-md border border-slate-300 px-2 py-1"
                placeholder="owner password"
                value={tenantForm.owner_password}
                onChange={(event) =>
                  setTenantForm({ ...tenantForm, owner_password: event.target.value })
                }
              />
              <Button disabled={!tenantForm.name || addTenant.isPending} onClick={() => addTenant.mutate()}>
                Create
              </Button>
            </div>
          </div>
          {tenants.isPending ? (
            <Skeleton rows={2} />
          ) : (
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="py-1">Name</th>
                  <th className="py-1">Slug</th>
                  <th className="py-1">Policy version</th>
                  <th className="py-1">Retention (days)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {tenants.data?.items.map((tenant) => (
                  <tr key={tenant.id}>
                    <td className="py-1">{tenant.name}</td>
                    <td className="py-1 font-mono text-xs">{tenant.slug}</td>
                    <td className="py-1">{tenant.policy_version}</td>
                    <td className="py-1">{tenant.retention_days}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}
    </div>
  )
}
