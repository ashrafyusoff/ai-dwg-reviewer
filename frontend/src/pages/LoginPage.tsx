import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { CheckCircle2, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'
import { GoogleSignInButton } from '@/components/GoogleSignInButton'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { api } from '@/lib/api'
import type { AuthStatus } from '@/types/api'

export function LoginPage() {
  const navigate = useNavigate()
  const [status, setStatus] = useState<AuthStatus | null>(null)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [clientId, setClientId] = useState('')
  const [showGoogleSetup, setShowGoogleSetup] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api
      .authMe()
      .then((res) => {
        setStatus(res)
        if (res.google_client_id) setClientId(res.google_client_id)
      })
      .catch(() => {})
  }, [])

  const handleLocalLogin = async () => {
    if (!email.trim() || !email.includes('@')) {
      toast.error('Please enter a valid email address.')
      return
    }
    setSaving(true)
    try {
      await api.localLogin(name.trim() || email.split('@')[0], email.trim())
      toast.success('Signed in.')
      navigate('/')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Sign-in failed')
    } finally {
      setSaving(false)
    }
  }

  const handleGoogleCredential = async (jwt: string) => {
    try {
      await api.googleTokenLogin(jwt)
      toast.success('Signed in with Google.')
      navigate('/')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Google sign-in failed')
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
              Sign in so your reviews, PDF reports, and 5-container history stay tied to your account.
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-4">
            {status?.authenticated && status.user ? (
              <Alert>
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                <AlertTitle className="text-xs font-semibold">Signed in as {status.user.name}</AlertTitle>
                <AlertDescription className="text-xs flex items-center justify-between gap-2 pt-1">
                  <span>{status.user.email}</span>
                  <Link to="/">
                    <Button size="sm">Open App</Button>
                  </Link>
                </AlertDescription>
              </Alert>
            ) : (
              <>
                {/* Google Account Chooser */}
                {status?.google_configured && status.google_client_id ? (
                  <div className="space-y-2">
                    <GoogleSignInButton
                      clientId={status.google_client_id}
                      onCredential={handleGoogleCredential}
                      onError={(m) => toast.error(m)}
                    />
                  </div>
                ) : (
                  <div className="text-center">
                    <button
                      type="button"
                      className="text-xs text-primary hover:underline"
                      onClick={() => setShowGoogleSetup((v) => !v)}
                    >
                      {showGoogleSetup ? 'Hide Google Sign-In Setup' : 'Enable Google Account Sign-In (1-field setup)'}
                    </button>
                  </div>
                )}

                {showGoogleSetup && (
                  <div className="border rounded-md p-3 space-y-2 text-xs bg-muted/40">
                    <p className="text-[11px] text-muted-foreground">
                      Google’s browser account picker requires a free Web Client ID from{' '}
                      <a
                        href="https://console.cloud.google.com/apis/credentials"
                        target="_blank"
                        rel="noreferrer"
                        className="text-primary underline"
                      >
                        Google Cloud Console
                      </a>{' '}
                      (add <code>http://127.0.0.1:5173</code> under Authorized JavaScript origins — no Client Secret needed).
                    </p>
                    <div className="flex gap-1.5">
                      <Input
                        placeholder="xxxx.apps.googleusercontent.com"
                        value={clientId}
                        onChange={(e) => setClientId(e.target.value)}
                      />
                      <Button
                        size="sm"
                        onClick={async () => {
                          const updated = await api.updateGoogleAuthConfig({ client_id: clientId.trim() })
                          setStatus(updated)
                          setShowGoogleSetup(false)
                          toast.success('Google Client ID saved.')
                        }}
                      >
                        Save
                      </Button>
                    </div>
                  </div>
                )}

                <div className="relative flex py-1 items-center">
                  <div className="flex-grow border-t" />
                  <span className="shrink mx-3 text-[11px] text-muted-foreground">or instant local sign-in</span>
                  <div className="flex-grow border-t" />
                </div>

                {/* Quick Local Sign-In */}
                <div className="space-y-2.5 text-xs">
                  <div className="space-y-1">
                    <Label className="text-xs">Name</Label>
                    <Input placeholder="e.g. Ashraf Yusoff" value={name} onChange={(e) => setName(e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Email</Label>
                    <Input
                      type="email"
                      placeholder="e.g. ashraf@company.com"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && handleLocalLogin()}
                    />
                  </div>
                  <Button className="w-full" onClick={handleLocalLogin} disabled={saving}>
                    {saving ? 'Signing in...' : 'Sign In'}
                  </Button>
                </div>
              </>
            )}

            {!status?.require_login && (
              <div className="text-center pt-1">
                <Link to="/" className="text-xs text-muted-foreground hover:text-foreground hover:underline">
                  Continue without signing in →
                </Link>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
