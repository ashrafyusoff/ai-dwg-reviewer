import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  CheckCircle2,
  FolderKanban,
  LogOut,
  Save,
  Settings,
  User as UserIcon,
} from 'lucide-react'
import { toast } from 'sonner'
import { GoogleSignInButton } from '@/components/GoogleSignInButton'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { api } from '@/lib/api'
import type { AuthStatus, ReviewQuotaInfo } from '@/types/api'

export function ProfilePage() {
  const navigate = useNavigate()
  const [auth, setAuth] = useState<AuthStatus | null>(null)
  const [quota, setQuota] = useState<ReviewQuotaInfo | null>(null)
  const [displayName, setDisplayName] = useState('')
  const [localName, setLocalName] = useState('')
  const [localEmail, setLocalEmail] = useState('')
  const [googleCid, setGoogleCid] = useState('')
  const [saving, setSaving] = useState(false)

  const load = () => {
    Promise.all([api.authMe(), api.reviewQuota()])
      .then(([a, q]) => {
        setAuth(a)
        setQuota(q)
        if (a.user?.name) setDisplayName(a.user.name)
        if (a.google_client_id) setGoogleCid(a.google_client_id)
      })
      .catch((e) => toast.error(e.message))
  }

  useEffect(() => {
    load()
  }, [])

  const saveProfileName = async () => {
    if (!displayName.trim()) return
    setSaving(true)
    try {
      const updated = await api.updateProfile({ name: displayName.trim() })
      setAuth(updated)
      toast.success('Profile updated.')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Update failed')
    } finally {
      setSaving(false)
    }
  }

  const handleLocalLogin = async () => {
    if (!localEmail.trim() || !localEmail.includes('@')) {
      toast.error('Enter a valid email address.')
      return
    }
    setSaving(true)
    try {
      const res = await api.localLogin(localName.trim() || localEmail.split('@')[0], localEmail.trim())
      setAuth(res)
      toast.success(`Signed in as ${res.user?.name}.`)
      load()
      // Notify sidebar to refresh user badge
      window.dispatchEvent(new Event('mdr-auth-changed'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Sign-in failed')
    } finally {
      setSaving(false)
    }
  }

  const handleGoogleCredential = async (jwt: string) => {
    try {
      const res = await api.googleTokenLogin(jwt)
      setAuth(res)
      toast.success(`Signed in with Google as ${res.user?.name}.`)
      load()
      window.dispatchEvent(new Event('mdr-auth-changed'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Google sign-in failed')
    }
  }

  const handleLogout = async () => {
    await api.logout()
    toast.success('Signed out.')
    window.dispatchEvent(new Event('mdr-auth-changed'))
    if (auth?.require_login) {
      navigate('/login')
    } else {
      load()
    }
  }

  return (
    <div className="p-6 space-y-6 max-w-[960px] w-full mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">User Profile & Settings</h1>
          <p className="text-sm text-muted-foreground">
            Manage your reviewer identity, switch accounts, check your 5-review container quota, or jump to Application Settings.
          </p>
        </div>
        <Link to="/settings">
          <Button variant="outline" size="sm">
            <Settings className="h-4 w-4 mr-1.5" />
            Application Settings
          </Button>
        </Link>
      </div>

      {/* Current Account */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base flex items-center gap-2">
            <UserIcon className="h-4 w-4 text-primary" />
            Active Reviewer Account
          </CardTitle>
          <CardDescription>
            Reviews, PDF report signatures, and your 5-container history limit are tied to this account.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {auth?.authenticated && auth.user ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 p-3 rounded-md border bg-secondary/40">
                <div className="flex items-center gap-3">
                  {auth.user.picture ? (
                    <img
                      src={auth.user.picture}
                      alt={auth.user.name}
                      className="h-11 w-11 rounded-full border"
                      referrerPolicy="no-referrer"
                    />
                  ) : (
                    <div className="h-11 w-11 rounded-full bg-primary text-primary-foreground flex items-center justify-center font-semibold">
                      {(auth.user.name || auth.user.email).slice(0, 2).toUpperCase()}
                    </div>
                  )}
                  <div>
                    <div className="font-semibold flex items-center gap-2">
                      {auth.user.name}
                      <Badge variant="default" className="text-[10px] capitalize">
                        {auth.user.provider} account
                      </Badge>
                    </div>
                    <div className="text-xs text-muted-foreground">{auth.user.email}</div>
                  </div>
                </div>
                <Button variant="outline" size="sm" onClick={handleLogout}>
                  <LogOut className="h-3.5 w-3.5 mr-1.5" />
                  Sign Out
                </Button>
              </div>

              <div className="flex flex-wrap items-end gap-3 max-w-md">
                <div className="flex-1 space-y-1">
                  <Label className="text-xs">Display Name (shown on PDF reports)</Label>
                  <Input value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
                </div>
                <Button size="sm" onClick={saveProfileName} disabled={saving}>
                  <Save className="h-3.5 w-3.5 mr-1.5" />
                  Save Name
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3 p-3 rounded-md border bg-muted/40">
              <div>
                <div className="text-sm font-medium">Local Engineer Mode (Not Signed In)</div>
                <div className="text-xs text-muted-foreground">
                  Using shared local profile (<code>local-user</code>). Sign in below with Google or your name & email.
                </div>
              </div>
              <Badge variant="secondary">Local Mode</Badge>
            </div>
          )}

          {/* Review Container Quota */}
          {quota && (
            <div className="flex flex-wrap items-center justify-between gap-3 p-3 rounded-md border text-xs">
              <div className="flex items-center gap-2">
                <FolderKanban className="h-4 w-4 text-primary" />
                <span>
                  Review Containers Used for <strong>{quota.owner_id}</strong>:{' '}
                  <strong>
                    {quota.used} / {quota.limit}
                  </strong>
                </span>
              </div>
              <Link to="/history">
                <Button variant="outline" size="sm" className="h-7 text-xs">
                  Manage Containers
                </Button>
              </Link>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Sign In / Switch Account */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Quick Local Profile Sign-In</CardTitle>
            <CardDescription className="text-xs">
              Instant sign-in with your name and email — works completely offline with zero external setup.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="space-y-1">
              <Label className="text-xs">Full Name</Label>
              <Input
                placeholder="e.g. Ashraf Yusoff"
                value={localName}
                onChange={(e) => setLocalName(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Email</Label>
              <Input
                type="email"
                placeholder="e.g. ashraf@company.com"
                value={localEmail}
                onChange={(e) => setLocalEmail(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleLocalLogin()}
              />
            </div>
            <Button size="sm" onClick={handleLocalLogin} disabled={saving}>
              <CheckCircle2 className="h-3.5 w-3.5 mr-1.5" />
              {auth?.authenticated ? 'Switch Profile' : 'Sign In'}
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Google Account Sign-In</CardTitle>
            <CardDescription className="text-xs">
              Opens Google’s browser account picker (pick your existing Chrome Google account in one click).
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {auth?.google_configured && auth.google_client_id ? (
              <div className="py-2">
                <GoogleSignInButton
                  clientId={auth.google_client_id}
                  onCredential={handleGoogleCredential}
                  onError={(m) => toast.error(m)}
                />
              </div>
            ) : (
              <div className="p-2.5 rounded border bg-muted/40 text-muted-foreground">
                Paste a Google Web Client ID below (no secret or redirect URI needed) to enable the Google account picker button.
              </div>
            )}

            <div className="space-y-1 pt-1 border-t">
              <Label className="text-xs">Google Client ID (optional)</Label>
              <div className="flex gap-1.5">
                <Input
                  placeholder="xxxx.apps.googleusercontent.com"
                  value={googleCid}
                  onChange={(e) => setGoogleCid(e.target.value)}
                />
                <Button
                  size="sm"
                  variant="outline"
                  onClick={async () => {
                    const updated = await api.updateGoogleAuthConfig({ client_id: googleCid.trim() })
                    setAuth(updated)
                    toast.success(googleCid.trim() ? 'Google Client ID saved.' : 'Google Client ID cleared.')
                  }}
                >
                  Save
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
