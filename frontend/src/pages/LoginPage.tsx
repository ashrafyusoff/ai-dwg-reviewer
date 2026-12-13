import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { AlertCircle, CheckCircle2, KeyRound, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { api } from '@/lib/api'
import type { AuthStatus } from '@/types/api'

export function LoginPage() {
  const [searchParams] = useSearchParams()
  const urlError = searchParams.get('error')
  const [status, setStatus] = useState<AuthStatus | null>(null)
  const [showSetup, setShowSetup] = useState(false)
  const [clientId, setClientId] = useState('')
  const [clientSecret, setClientSecret] = useState('')
  const [redirectUri, setRedirectUri] = useState('http://127.0.0.1:5173/api/auth/google/callback')
  const [saving, setSaving] = useState(false)

  const load = () => {
    api
      .authMe()
      .then((res) => {
        setStatus(res)
        if (res.redirect_uri) setRedirectUri(res.redirect_uri)
        if (!res.google_configured) setShowSetup(true)
      })
      .catch(() => {})
  }

  useEffect(() => {
    load()
  }, [])

  const saveGoogleSetup = async () => {
    if (!clientId.trim() || !clientSecret.trim()) {
      toast.error('Enter both Google OAuth Client ID and Client Secret.')
      return
    }
    setSaving(true)
    try {
      const updated = await api.updateGoogleAuthConfig({
        client_id: clientId.trim(),
        client_secret: clientSecret.trim(),
        redirect_uri: redirectUri.trim(),
      })
      setStatus(updated)
      setClientId('')
      setClientSecret('')
      toast.success('Google SSO credentials saved securely. You can sign in with Google now.')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to save Google SSO settings')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-6">
      <div className="w-full max-w-md space-y-4">
        <Card>
          <CardHeader className="text-center space-y-2">
            <div className="mx-auto h-11 w-11 rounded-lg bg-primary text-primary-foreground flex items-center justify-center">
              <ShieldCheck className="h-6 w-6" />
            </div>
            <CardTitle className="text-xl">AI Mechanical Drawing Reviewer</CardTitle>
            <CardDescription className="text-xs">
              Sign in with your Google account so your review containers (up to 5 per user) and verification history stay tied to your identity.
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-4">
            {urlError && (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertTitle className="text-xs font-semibold">Sign-In Notice</AlertTitle>
                <AlertDescription className="text-xs">
                  {urlError === 'google_not_configured'
                    ? 'Google SSO is not configured yet. Add your Google OAuth Client ID & Secret below.'
                    : urlError}
                </AlertDescription>
              </Alert>
            )}

            {status?.authenticated && status.user ? (
              <Alert>
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                <AlertTitle className="text-xs font-semibold">Signed in as {status.user.name}</AlertTitle>
                <AlertDescription className="text-xs flex items-center justify-between gap-2 pt-1">
                  <span>{status.user.email}</span>
                  <Link to="/">
                    <Button size="sm">Go to Dashboard</Button>
                  </Link>
                </AlertDescription>
              </Alert>
            ) : (
              <Button
                className="w-full"
                size="lg"
                disabled={!status?.google_configured}
                onClick={() => {
                  window.location.href = '/api/auth/google/login'
                }}
              >
                <svg className="h-4 w-4 mr-2" viewBox="0 0 24 24" aria-hidden="true">
                  <path
                    fill="currentColor"
                    d="M21.35 11.1h-9.17v2.73h6.51c-.33 3.81-3.5 5.44-6.5 5.44C8.36 19.27 5 16.25 5 12c0-4.1 3.2-7.27 7.2-7.27c3.09 0 4.9 1.97 4.9 1.97L19 4.72S16.56 2 12.1 2C6.42 2 2.03 6.8 2.03 12c0 5.05 4.13 10 10.22 10c5.35 0 9.25-3.67 9.25-9.09c0-1.15-.15-1.81-.15-1.81Z"
                  />
                </svg>
                Sign in with Google
              </Button>
            )}

            <div className="flex items-center justify-between text-xs pt-1">
              <button
                type="button"
                className="text-primary hover:underline flex items-center gap-1"
                onClick={() => setShowSetup((v) => !v)}
              >
                <KeyRound className="h-3 w-3" />
                {showSetup ? 'Hide Google SSO Setup' : 'Configure Google OAuth Client'}
              </button>
              {!status?.require_login && (
                <Link to="/" className="text-muted-foreground hover:text-foreground hover:underline">
                  Continue in Local Mode →
                </Link>
              )}
            </div>

            {showSetup && (
              <div className="border-t pt-3 space-y-2.5 text-xs">
                <div className="bg-muted/60 rounded p-2.5 space-y-1 text-[11px] text-muted-foreground">
                  <div className="font-semibold text-foreground">Quick Google SSO Setup (Free)</div>
                  <div>
                    1. Open{' '}
                    <a
                      href="https://console.cloud.google.com/apis/credentials"
                      target="_blank"
                      rel="noreferrer"
                      className="text-primary underline"
                    >
                      Google Cloud Console → Credentials
                    </a>
                    .
                  </div>
                  <div>2. Create an <strong>OAuth 2.0 Client ID</strong> (Application type: <strong>Web application</strong>).</div>
                  <div>
                    3. Add Authorized Redirect URI:{' '}
                    <code className="bg-background px-1 py-0.5 rounded border select-all">{redirectUri}</code>
                  </div>
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Google Client ID</Label>
                  <Input
                    placeholder={status?.google_client_id_masked || 'xxxx.apps.googleusercontent.com'}
                    value={clientId}
                    onChange={(e) => setClientId(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Google Client Secret</Label>
                  <Input
                    type="password"
                    placeholder={status?.has_client_secret ? 'Saved — paste to replace' : 'GOCSPX-...'}
                    value={clientSecret}
                    onChange={(e) => setClientSecret(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Authorized Redirect URI</Label>
                  <Input value={redirectUri} onChange={(e) => setRedirectUri(e.target.value)} />
                </div>
                <Button size="sm" className="w-full" onClick={saveGoogleSetup} disabled={saving}>
                  {saving ? 'Saving...' : 'Save Google SSO Credentials'}
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
