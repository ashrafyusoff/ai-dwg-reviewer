import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import {
  BookOpen,
  Bot,
  ClipboardCheck,
  FilePlus2,
  FolderKanban,
  History,
  LayoutDashboard,
  Moon,
  Settings,
  ShieldCheck,
  Sun,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/reviews/new', label: 'New Drawing Review', icon: FilePlus2 },
  { to: '/standards', label: 'Engineering Standards', icon: BookOpen },
  { to: '/references', label: 'Reference Drawings', icon: FolderKanban },
  { to: '/rules', label: 'Rules & Checklists', icon: ClipboardCheck },
  { to: '/history', label: 'Review History', icon: History },
  { to: '/agents', label: 'AI Agent Settings', icon: Bot },
  { to: '/settings', label: 'Application Settings', icon: Settings },
]

export function Layout() {
  const [dark, setDark] = useState(false)
  const [backendOk, setBackendOk] = useState<boolean | null>(null)

  useEffect(() => {
    api
      .health()
      .then(() => setBackendOk(true))
      .catch(() => setBackendOk(false))
    api
      .getSettings()
      .then((res) => {
        const isDark = res.settings.general.theme === 'dark'
        setDark(isDark)
        document.documentElement.classList.toggle('dark', isDark)
      })
      .catch(() => {})
  }, [])

  const toggleTheme = () => {
    const next = !dark
    setDark(next)
    document.documentElement.classList.toggle('dark', next)
    api.patchSettings('general', { theme: next ? 'dark' : 'light' }).catch(() => {})
  }

  return (
    <div className="min-h-screen flex bg-background text-foreground">
      {/* Sidebar */}
      <aside className="w-60 shrink-0 border-r bg-card flex flex-col">
        <div className="px-4 py-4 border-b flex items-center gap-2.5">
          <div className="h-8 w-8 rounded-md bg-primary text-primary-foreground flex items-center justify-center shrink-0">
            <ShieldCheck className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="text-sm font-semibold leading-tight truncate">Drawing Reviewer</div>
            <div className="text-[11px] text-muted-foreground truncate">Semiconductor Mech. QA</div>
          </div>
        </div>

        <nav className="flex-1 p-2.5 space-y-0.5 overflow-y-auto">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-2.5 px-3 py-2 rounded-md text-sm transition-colors',
                  isActive
                    ? 'bg-primary text-primary-foreground font-medium'
                    : 'text-muted-foreground hover:bg-secondary hover:text-foreground',
                )
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span className="truncate">{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="p-3 border-t space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <span
                className={cn(
                  'h-2 w-2 rounded-full',
                  backendOk === true ? 'bg-emerald-500' : backendOk === false ? 'bg-red-500' : 'bg-amber-400',
                )}
              />
              {backendOk === true ? 'Local Engine Online' : backendOk === false ? 'Backend Offline' : 'Connecting...'}
            </span>
            <Button variant="ghost" size="icon" className="h-7 w-7" onClick={toggleTheme} title="Toggle light/dark theme">
              {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            </Button>
          </div>
          <p className="text-[10px] leading-snug text-muted-foreground">
            Engineering assistant only. All data stored locally in SQLite. Human approval required.
          </p>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 flex flex-col overflow-x-hidden">
        <Outlet />
      </main>
    </div>
  )
}
