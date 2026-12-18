import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { NavLink, Navigate, Outlet, Route, Routes } from 'react-router-dom'
import { Button } from './components/ui'
import { AuthProvider, useAuth } from './lib/auth'
import Overview from './pages/Overview'
import Audit from './pages/Audit'
import Queue from './pages/Queue'
import Events from './pages/Events'
import Policy from './pages/Policy'
import Playground from './pages/Playground'
import Integrations from './pages/Integrations'
import Team from './pages/Team'
import System from './pages/System'
import Login from './pages/Login'
import type { Role } from './lib/types'

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
})

type NavItem = { to: string; label: string; roles: Role[] }

const NAV: NavItem[] = [
  { to: '/', label: 'Overview', roles: ['owner', 'moderator'] },
  { to: '/queue', label: 'Review queue', roles: ['owner', 'moderator'] },
  { to: '/events', label: 'Decisions', roles: ['owner', 'moderator'] },
  { to: '/policy', label: 'Policy & rules', roles: ['owner'] },
  { to: '/audit', label: 'Audit', roles: ['owner', 'moderator'] },
  { to: '/playground', label: 'Playground', roles: ['owner', 'moderator'] },
  { to: '/integrations', label: 'Integrations', roles: ['owner'] },
  { to: '/team', label: 'Team', roles: ['owner', 'admin'] },
  { to: '/system', label: 'System', roles: ['owner', 'admin'] },
]

function Shell() {
  const { user, logout } = useAuth()
  if (!user) return <Navigate to="/login" replace />

  const items = NAV.filter((item) => item.roles.includes(user.role))
  return (
    <div className="min-h-screen bg-slate-50 text-slate-800">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center gap-4 px-4 py-2">
          <span className="text-sm font-semibold">ShopShield AI</span>
          <nav className="flex flex-1 gap-1 overflow-x-auto text-sm">
            {items.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) =>
                  `rounded px-2 py-1 ${
                    isActive ? 'bg-indigo-50 font-medium text-indigo-700' : 'text-slate-600 hover:bg-slate-100'
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
          <span className="hidden text-xs text-slate-500 sm:inline">
            {user.email} · {user.role}
          </span>
          <Button variant="ghost" onClick={logout}>
            Sign out
          </Button>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-4">
        <Outlet />
      </main>
    </div>
  )
}

function Guard({ roles, children }: { roles: Role[]; children: React.ReactNode }) {
  const { user } = useAuth()
  if (!user) return <Navigate to="/login" replace />
  if (!roles.includes(user.role)) return <Navigate to={user.role === 'admin' ? '/system' : '/'} replace />
  return <>{children}</>
}

function Landing() {
  const { user } = useAuth()
  return <Navigate to={user?.role === 'admin' ? '/system' : '/'} replace />
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<Shell />}>
            <Route index element={<Overview />} />
            <Route path="/queue" element={<Queue />} />
            <Route path="/events" element={<Events />} />
            <Route
              path="/policy"
              element={
                <Guard roles={['owner']}>
                  <Policy />
                </Guard>
              }
            />
            <Route path="/audit" element={<Audit />} />
            <Route path="/playground" element={<Playground />} />
            <Route
              path="/integrations"
              element={
                <Guard roles={['owner']}>
                  <Integrations />
                </Guard>
              }
            />
            <Route
              path="/team"
              element={
                <Guard roles={['owner', 'admin']}>
                  <Team />
                </Guard>
              }
            />
            <Route
              path="/system"
              element={
                <Guard roles={['owner', 'admin']}>
                  <System />
                </Guard>
              }
            />
          </Route>
          <Route path="*" element={<Landing />} />
        </Routes>
      </AuthProvider>
    </QueryClientProvider>
  )
}
