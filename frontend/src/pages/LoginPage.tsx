import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Building2, CheckCircle2, ChevronLeft, Mail } from 'lucide-react'
import { toast } from 'sonner'
import { GoogleSignInButton } from '@/components/GoogleSignInButton'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { api } from '@/lib/api'
import type { AuthStatus } from '@/types/api'

type LoginStep = 'main' | 'email' | 'google' | 'microsoft' | 'company'

function GoogleIcon() {
  return (
    <svg className="h-5 w-5 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.49 12.27c0-.79-.07-1.54-.2-2.27H12v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.56-5.17 3.56-8.82Z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96H1.29v3.09C3.26 21.3 7.31 24 12 24Z"
      />
      <path
        fill="#FBBC05"
        d="M5.27 14.29A7.12 7.12 0 0 1 4.9 12c0-.79.14-1.56.37-2.29V6.62H1.29A11.98 11.98 0 0 0 0 12c0 1.94.46 3.77 1.29 5.38l3.98-3.09Z"
      />
      <path
        fill="#EA4335"
        d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96Z"
      />
    </svg>
  )
}

function MicrosoftIcon() {
  return (
    <svg className="h-5 w-5 shrink-0" viewBox="0 0 21 21" aria-hidden="true">
      <rect x="1" y="1" width="9" height="9" fill="#F25022" />
      <rect x="11" y="1" width="9" height="9" fill="#7FBA00" />
      <rect x="1" y="11" width="9" height="9" fill="#00A4EF" />
      <rect x="11" y="11" width="9" height="9" fill="#FFB900" />
    </svg>
  )
}

export function LoginPage() {
  const navigate = useNavigate()
  const [step, setStep] = useState<LoginStep>('main')
  const [status, setStatus] = useState<AuthStatus | null>(null)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [clientId, setClientId] = useState('')
  const [editingCid, setEditingCid] = useState(false)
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

  const handleEmailLogin = async () => {
    if (!email.trim() || !email.includes('@')) {
      toast.error('Please enter a valid email address.')
      return
    }
    setSaving(true)
    try {
      await api.localLogin(name.trim() || email.split('@')[0], email.trim())
      window.dispatchEvent(new Event('mdr-auth-changed'))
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
      window.dispatchEvent(new Event('mdr-auth-changed'))
      toast.success('Signed in with Google.')
      navigate('/')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Google sign-in failed')
    }
  }

  const saveClientId = async () => {
    if (!clientId.trim()) {
      toast.error('Enter your Google Web Client ID.')
      return
    }
    setSaving(true)
    try {
      const updated = await api.updateGoogleAuthConfig({ client_id: clientId.trim() })
      setStatus(updated)
      setEditingCid(false)
      toast.success('Google Sign-In enabled.')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to save Client ID')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 dark:bg-background p-6">
      <div className="w-full max-w-[400px] bg-card border rounded-2xl shadow-sm p-7 space-y-5">
        {/* MAIN VIEW (Canva-inspired stacked sign-in card) */}
        {step === 'main' && (
          <>
            <div className="space-y-2">
              <div className="flex items-start gap-2">
                {!status?.require_login && (
                  <button
                    type="button"
                    onClick={() => navigate('/')}
                    title="Back to Dashboard"
                    className="mt-1 p-1 -ml-1.5 rounded-md hover:bg-secondary text-foreground transition-colors cursor-pointer"
                  >
                    <ChevronLeft className="h-5 w-5" />
                  </button>
                )}
                <h1 className="text-[24px] font-bold leading-tight tracking-tight text-foreground">
                  Log in or sign up in seconds
                </h1>
              </div>
              <p className="text-[13px] leading-relaxed text-muted-foreground">
                Use your Google, company Microsoft, or email account to access Mechanical Drawing Reviewer and manage
                your 5 review containers.
              </p>
            </div>

            {status?.authenticated && status.user && (
              <div className="flex items-center justify-between gap-2 rounded-lg border bg-emerald-50/70 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-800 px-3 py-2.5 text-xs">
                <div className="flex items-center gap-2 min-w-0">
                  <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
                  <div className="truncate">
                    <div className="font-semibold truncate">{status.user.name}</div>
                    <div className="text-[11px] text-muted-foreground truncate">{status.user.email}</div>
                  </div>
                </div>
                <Link to="/">
                  <Button size="sm" className="h-7 text-xs">
                    Continue
                  </Button>
                </Link>
              </div>
            )}

            <div className="space-y-2.5">
              <button
                type="button"
                onClick={() => setStep('google')}
                className="w-full h-11 px-4 rounded-lg border border-input bg-background hover:bg-secondary/70 transition-colors flex items-center cursor-pointer"
              >
                <GoogleIcon />
                <span className="flex-1 text-center text-sm font-semibold pr-5">Continue with Google</span>
              </button>

              <button
                type="button"
                onClick={() => setStep('microsoft')}
                className="w-full h-11 px-4 rounded-lg border border-input bg-background hover:bg-secondary/70 transition-colors flex items-center cursor-pointer"
              >
                <MicrosoftIcon />
                <span className="flex-1 text-center text-sm font-semibold pr-5">Continue with Microsoft</span>
              </button>

              <button
                type="button"
                onClick={() => setStep('email')}
                className="w-full h-11 px-4 rounded-lg border border-input bg-background hover:bg-secondary/70 transition-colors flex items-center cursor-pointer"
              >
                <Mail className="h-5 w-5 shrink-0 text-foreground" />
                <span className="flex-1 text-center text-sm font-semibold pr-5">Continue with email</span>
              </button>
            </div>

            <div className="text-center pt-1">
              <button
                type="button"
                onClick={() => (status?.require_login ? setStep('email') : navigate('/'))}
                className="text-sm font-semibold text-foreground hover:underline cursor-pointer"
              >
                {status?.require_login ? 'Continue another way' : 'Continue in local mode'}
              </button>
            </div>

            <p className="text-[12px] leading-relaxed text-muted-foreground">
              All supplier drawings and review records stay stored locally on your machine. Cloud AI is only invoked
              when you click <strong className="text-foreground font-medium">Start AI Review</strong>.
            </p>

            <div className="pt-2 border-t">
              <button
                type="button"
                onClick={() => setStep('company')}
                className="flex items-center gap-2.5 text-sm font-semibold text-foreground hover:text-primary transition-colors cursor-pointer"
              >
                <Building2 className="h-4 w-4 text-muted-foreground" />
                <span>Deploying for your department or company</span>
              </button>
            </div>
          </>
        )}

        {/* STEP 2A: CONTINUE WITH EMAIL */}
        {step === 'email' && (
          <div className="space-y-4">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setStep('main')}
                className="p-1 -ml-1.5 rounded-md hover:bg-secondary cursor-pointer"
              >
                <ChevronLeft className="h-5 w-5" />
              </button>
              <h2 className="text-xl font-bold tracking-tight">Continue with email</h2>
            </div>
            <p className="text-xs text-muted-foreground">
              Enter your name and email to sign in immediately. Your 5 review containers and PDF report signature will
              be tied to this profile.
            </p>
            <div className="space-y-3 text-xs">
              <div className="space-y-1">
                <Label className="text-xs">Work or personal email</Label>
                <Input
                  type="email"
                  autoFocus
                  placeholder="engineer@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && handleEmailLogin()}
                />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Full name</Label>
                <Input
                  placeholder="e.g. Ashraf Yusoff"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && handleEmailLogin()}
                />
              </div>
              <Button className="w-full h-10" onClick={handleEmailLogin} disabled={saving}>
                {saving ? 'Signing in...' : 'Continue'}
              </Button>
            </div>
          </div>
        )}

        {/* STEP 2B: CONTINUE WITH GOOGLE */}
        {step === 'google' && (
          <div className="space-y-4">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setStep('main')}
                className="p-1 -ml-1.5 rounded-md hover:bg-secondary cursor-pointer"
              >
                <ChevronLeft className="h-5 w-5" />
              </button>
              <h2 className="text-xl font-bold tracking-tight">Continue with Google</h2>
            </div>

            {status?.google_configured && status.google_client_id && !editingCid ? (
              <div className="space-y-3">
                <p className="text-xs text-muted-foreground">
                  Click below to pick your browser’s signed-in Google account:
                </p>
                <div className="py-2">
                  <GoogleSignInButton
                    clientId={status.google_client_id}
                    onCredential={handleGoogleCredential}
                    onError={(m) => toast.error(m)}
                  />
                </div>
                <div className="text-center">
                  <button
                    type="button"
                    onClick={() => setEditingCid(true)}
                    className="text-xs text-muted-foreground hover:text-foreground hover:underline cursor-pointer"
                  >
                    Change Google Client ID
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-3 text-xs">
                <p className="text-muted-foreground leading-relaxed">
                  Google requires one free Web Client ID to open its browser account picker on{' '}
                  <code className="bg-muted px-1 py-0.5 rounded">http://127.0.0.1:5173</code> (no Client Secret or
                  Redirect URI needed). Create one in{' '}
                  <a
                    href="https://console.cloud.google.com/apis/credentials"
                    target="_blank"
                    rel="noreferrer"
                    className="text-primary underline"
                  >
                    Google Cloud Console
                  </a>{' '}
                  and paste it once below:
                </p>
                <div className="space-y-1">
                  <Label className="text-xs">Google Web Client ID</Label>
                  <Input
                    placeholder="xxxx.apps.googleusercontent.com"
                    value={clientId}
                    onChange={(e) => setClientId(e.target.value)}
                  />
                </div>
                <Button className="w-full" onClick={saveClientId} disabled={saving}>
                  {saving ? 'Saving...' : 'Save & Show Google Account Picker'}
                </Button>
                <div className="text-center">
                  <button
                    type="button"
                    onClick={() => setStep('email')}
                    className="text-xs text-primary hover:underline cursor-pointer"
                  >
                    Or continue with email immediately →
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* STEP 2C: CONTINUE WITH MICROSOFT */}
        {step === 'microsoft' && (
          <div className="space-y-4">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setStep('main')}
                className="p-1 -ml-1.5 rounded-md hover:bg-secondary cursor-pointer"
              >
                <ChevronLeft className="h-5 w-5" />
              </button>
              <h2 className="text-xl font-bold tracking-tight">Continue with Microsoft</h2>
            </div>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Company Microsoft Entra ID (Azure AD) login is enabled when deploying this application to your company’s
              Stage 2 / Stage 3 internal server (see <code>docs/DEPLOYMENT_STAGES.md</code>).
            </p>
            <p className="text-xs text-muted-foreground leading-relaxed">
              For local workstation use right now, you can sign in with your company email directly:
            </p>
            <Button className="w-full" onClick={() => setStep('email')}>
              Sign in with company email now
            </Button>
          </div>
        )}

        {/* STEP 2D: COMPANY / DEPARTMENT DEPLOYMENT */}
        {step === 'company' && (
          <div className="space-y-4">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setStep('main')}
                className="p-1 -ml-1.5 rounded-md hover:bg-secondary cursor-pointer"
              >
                <ChevronLeft className="h-5 w-5" />
              </button>
              <h2 className="text-xl font-bold tracking-tight">Department & Company Setup</h2>
            </div>
            <div className="space-y-2 text-xs text-muted-foreground leading-relaxed">
              <p>
                For confidential supplier drawings across your department, deploy using the included{' '}
                <code className="bg-muted px-1 py-0.5 rounded">deploy/docker-compose.yml</code> stack:
              </p>
              <ul className="list-disc pl-4 space-y-1">
                <li>
                  <strong className="text-foreground">AI Model:</strong> Configure <strong>Azure AI (Copilot)</strong>{' '}
                  in AI Agent Settings using your company’s Azure tenant deployment.
                </li>
                <li>
                  <strong className="text-foreground">Database:</strong> PostgreSQL + Alembic migrations + shared NAS /
                  Azure Blob storage.
                </li>
                <li>
                  <strong className="text-foreground">Login:</strong> Microsoft Entra ID (Azure AD) SSO behind corporate
                  HTTPS/VPN.
                </li>
              </ul>
            </div>
            <div className="flex gap-2">
              <Button variant="outline" className="flex-1" onClick={() => setStep('main')}>
                Back
              </Button>
              <Link to="/agents" className="flex-1">
                <Button className="w-full">AI Agent Settings</Button>
              </Link>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
