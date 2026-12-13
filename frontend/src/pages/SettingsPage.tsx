import { useEffect, useState } from 'react'
import { Database, FolderOpen, KeyRound, Save, Sparkles } from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, formatBytes } from '@/lib/api'
import type { AppSettingsResponse, AuthStatus } from '@/types/api'

export function SettingsPage() {
  const [data, setData] = useState<AppSettingsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [installingSample, setInstallingSample] = useState(false)

  const [general, setGeneral] = useState({
    default_provider: 'gemini',
    theme: 'light',
    company_name: '',
    default_reviewer: '',
    max_reviews_per_user: 5,
  })
  const [pdf, setPdf] = useState({ viewer_dpi: 150, viewer_hires_dpi: 300, ocr_mode: 'auto', ocr_dpi: 300 })
  const [aiProc, setAiProc] = useState({
    render_dpi: 200,
    max_pages: 4,
    tile_large_sheets: true,
    tile_max_px: 1800,
    send_native_pdf: false,
    temperature: 0.1,
    max_output_tokens: 8192,
    timeout_s: 240,
    max_reference_chunks: 12,
    max_extracted_features: 400,
  })
  const [storage, setStorage] = useState({ data_dir: '', report_output_dir: '' })
  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(null)
  const [ssoClientId, setSsoClientId] = useState('')
  const [ssoClientSecret, setSsoClientSecret] = useState('')
  const [ssoRedirectUri, setSsoRedirectUri] = useState('http://127.0.0.1:5173/api/auth/google/callback')
  const [ssoRequireLogin, setSsoRequireLogin] = useState(false)

  const load = () => {
    setLoading(true)
    Promise.all([api.getSettings(), api.authMe()])
      .then(([res, auth]) => {
        setData(res)
        setGeneral(res.settings.general)
        setPdf(res.settings.pdf)
        setAiProc(res.settings.ai_processing)
        setStorage({
          data_dir: res.storage.configured_data_dir,
          report_output_dir: res.storage.report_output_dir,
        })
        setAuthStatus(auth)
        setSsoRedirectUri(auth.redirect_uri || 'http://127.0.0.1:5173/api/auth/google/callback')
        setSsoRequireLogin(auth.require_login)
      })
      .catch((e) => toast.error(e.message))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [])

  const saveSection = async (section: string, values: Record<string, unknown>) => {
    setSaving(true)
    try {
      const updated = await api.patchSettings(section, values)
      setData(updated)
      if (section === 'general') {
        document.documentElement.classList.toggle('dark', values.theme === 'dark')
      }
      toast.success('Settings saved.')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  const installSample = async () => {
    setInstallingSample(true)
    try {
      const res = await api.installSampleDataset()
      toast.success(`Fictional sample dataset ready. Sample drawing PDF saved at: ${res.sample_supplier_pdf}`)
      load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to install sample dataset')
    } finally {
      setInstallingSample(false)
    }
  }

  if (loading && !data) {
    return <div className="p-6 text-sm text-muted-foreground">Loading settings...</div>
  }

  return (
    <div className="p-6 space-y-6 max-w-[1200px] w-full mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Application Settings</h1>
          <p className="text-sm text-muted-foreground">
            Configure local storage paths, PDF rendering & OCR quality, AI processing parameters, and UI theme.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={installSample} disabled={installingSample}>
          <Sparkles className="h-4 w-4 mr-1.5" />
          {installingSample ? 'Installing...' : 'Install Fictional Sample Dataset'}
        </Button>
      </div>

      {/* General Settings */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">General & Appearance</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 text-xs">
            <div className="space-y-1">
              <Label className="text-xs">Default AI Provider</Label>
              <Select value={general.default_provider} onValueChange={(v) => setGeneral({ ...general, default_provider: v })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="gemini">Gemini Agent</SelectItem>
                  <SelectItem value="azure">Azure AI (Copilot)</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Application Theme</Label>
              <Select value={general.theme} onValueChange={(v) => setGeneral({ ...general, theme: v })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="light">Professional Light (Default)</SelectItem>
                  <SelectItem value="dark">Dark Theme</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Organization / Report Header</Label>
              <Input
                placeholder="e.g. Equipment Mechanical Engineering"
                value={general.company_name}
                onChange={(e) => setGeneral({ ...general, company_name: e.target.value })}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Default Reviewer Name</Label>
              <Input
                placeholder="Pre-filled in new reviews"
                value={general.default_reviewer}
                onChange={(e) => setGeneral({ ...general, default_reviewer: e.target.value })}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Max Review Containers / User</Label>
              <Input
                type="number"
                min={1}
                max={50}
                value={general.max_reviews_per_user}
                onChange={(e) => setGeneral({ ...general, max_reviews_per_user: Math.max(1, Number(e.target.value) || 5) })}
              />
            </div>
          </div>
          <Button size="sm" disabled={saving} onClick={() => saveSection('general', general)}>
            <Save className="h-3.5 w-3.5 mr-1.5" />
            Save General Settings
          </Button>
        </CardContent>
      </Card>

      {/* PDF & OCR Quality */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">PDF Rendering & Local OCR Settings</CardTitle>
          <CardDescription>High DPI preserves small dimension text and GD&T symbols on large drawing sheets.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 text-xs">
            <div className="space-y-1">
              <Label className="text-xs">Viewer Standard DPI</Label>
              <Input
                type="number"
                value={pdf.viewer_dpi}
                onChange={(e) => setPdf({ ...pdf, viewer_dpi: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Viewer HD Mode DPI</Label>
              <Input
                type="number"
                value={pdf.viewer_hires_dpi}
                onChange={(e) => setPdf({ ...pdf, viewer_hires_dpi: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">OCR Fallback Mode</Label>
              <Select value={pdf.ocr_mode} onValueChange={(v) => setPdf({ ...pdf, ocr_mode: v })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="auto">Auto (scanned pages only)</SelectItem>
                  <SelectItem value="always">Always run OCR</SelectItem>
                  <SelectItem value="never">Disabled (vector text only)</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label className="text-xs">OCR Render DPI</Label>
              <Input
                type="number"
                value={pdf.ocr_dpi}
                onChange={(e) => setPdf({ ...pdf, ocr_dpi: Number(e.target.value) })}
              />
            </div>
          </div>
          <Button size="sm" disabled={saving} onClick={() => saveSection('pdf', pdf)}>
            <Save className="h-3.5 w-3.5 mr-1.5" />
            Save PDF Settings
          </Button>
        </CardContent>
      </Card>

      {/* AI Processing Settings */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">AI Processing & Image Tiling</CardTitle>
          <CardDescription>Controls resolution, large-sheet tiling, token budget, and RAG retrieval limits.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-xs">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="space-y-1">
              <Label className="text-xs">AI Render DPI</Label>
              <Input
                type="number"
                value={aiProc.render_dpi}
                onChange={(e) => setAiProc({ ...aiProc, render_dpi: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Max Pages Sent to AI</Label>
              <Input
                type="number"
                value={aiProc.max_pages}
                onChange={(e) => setAiProc({ ...aiProc, max_pages: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Temperature</Label>
              <Input
                type="number"
                step="0.05"
                value={aiProc.temperature}
                onChange={(e) => setAiProc({ ...aiProc, temperature: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Timeout (seconds)</Label>
              <Input
                type="number"
                value={aiProc.timeout_s}
                onChange={(e) => setAiProc({ ...aiProc, timeout_s: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Max Output Tokens</Label>
              <Input
                type="number"
                value={aiProc.max_output_tokens}
                onChange={(e) => setAiProc({ ...aiProc, max_output_tokens: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Max RAG Chunks</Label>
              <Input
                type="number"
                value={aiProc.max_reference_chunks}
                onChange={(e) => setAiProc({ ...aiProc, max_reference_chunks: Number(e.target.value) })}
              />
            </div>
            <div className="flex items-center justify-between border rounded p-2 col-span-2">
              <div>
                <div className="font-medium">Tile Large Drawing Sheets</div>
                <div className="text-[10px] text-muted-foreground">Split large A0–A2 sheets into overlapping high-res tiles</div>
              </div>
              <Switch
                checked={aiProc.tile_large_sheets}
                onCheckedChange={(v) => setAiProc({ ...aiProc, tile_large_sheets: v })}
              />
            </div>
          </div>
          <Button size="sm" disabled={saving} onClick={() => saveSection('ai_processing', aiProc)}>
            <Save className="h-3.5 w-3.5 mr-1.5" />
            Save AI Processing Settings
          </Button>
        </CardContent>
      </Card>

      {/* Local Storage Directories */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base flex items-center gap-2">
            <Database className="h-4 w-4 text-primary" />
            Local Database & File Storage
          </CardTitle>
          <CardDescription>
            All SQLite records, supplier PDFs, standards, references, and review reports remain strictly on this Windows machine.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-xs">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-1">
              <Label className="text-xs flex items-center gap-1">
                <FolderOpen className="h-3.5 w-3.5" />
                Document Storage Directory (takes effect after restart)
              </Label>
              <Input value={storage.data_dir} onChange={(e) => setStorage({ ...storage, data_dir: e.target.value })} />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Additional Report Output Copy Directory (optional)</Label>
              <Input
                placeholder="e.g. C:\Reports\DrawingReviews"
                value={storage.report_output_dir}
                onChange={(e) => setStorage({ ...storage, report_output_dir: e.target.value })}
              />
            </div>
          </div>
          <Button size="sm" variant="outline" disabled={saving} onClick={() => saveSection('storage', storage)}>
            <Save className="h-3.5 w-3.5 mr-1.5" />
            Save Storage Paths
          </Button>

          {data && (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Folder</TableHead>
                  <TableHead>Path</TableHead>
                  <TableHead className="text-right">Files</TableHead>
                  <TableHead className="text-right">Size</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {Object.entries(data.storage.folders).map(([name, info]) => (
                  <TableRow key={name}>
                    <TableCell className="font-mono">{name}/</TableCell>
                    <TableCell className="text-muted-foreground font-mono text-[11px]">{info.path}</TableCell>
                    <TableCell className="text-right tabular-nums">{info.file_count}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatBytes(info.size_bytes)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Google SSO Configuration */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <CardTitle className="text-base flex items-center gap-2">
                <KeyRound className="h-4 w-4 text-primary" />
                Single Sign-On (Google OAuth 2.0)
              </CardTitle>
              <CardDescription>
                Allow engineers to sign in with their Google account. Each signed-in user gets isolated reviews and a 5-container quota.
              </CardDescription>
            </div>
            {authStatus && (
              <Badge variant={authStatus.google_configured ? 'default' : 'secondary'}>
                {authStatus.google_configured ? 'Configured' : 'Not Configured'}
              </Badge>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-4 text-xs">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-1">
              <Label className="text-xs">Google OAuth Client ID</Label>
              <Input
                placeholder={authStatus?.google_client_id_masked || 'xxxx.apps.googleusercontent.com'}
                value={ssoClientId}
                onChange={(e) => setSsoClientId(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Google OAuth Client Secret</Label>
              <Input
                type="password"
                placeholder={authStatus?.has_client_secret ? 'Saved in Credential Manager — enter to replace' : 'GOCSPX-...'}
                value={ssoClientSecret}
                onChange={(e) => setSsoClientSecret(e.target.value)}
              />
            </div>
            <div className="space-y-1 md:col-span-2">
              <Label className="text-xs">Authorized Redirect URI (copy into Google Cloud Console)</Label>
              <Input value={ssoRedirectUri} onChange={(e) => setSsoRedirectUri(e.target.value)} />
            </div>
          </div>

          <div className="flex items-center justify-between border rounded p-2.5">
            <div>
              <div className="font-medium">Require Google SSO Sign-In</div>
              <div className="text-[11px] text-muted-foreground">
                When enabled, visitors must sign in at /login before accessing the dashboard.
              </div>
            </div>
            <Switch checked={ssoRequireLogin} onCheckedChange={setSsoRequireLogin} />
          </div>

          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              disabled={saving}
              onClick={async () => {
                setSaving(true)
                try {
                  const res = await api.updateGoogleAuthConfig({
                    client_id: ssoClientId.trim() || undefined,
                    client_secret: ssoClientSecret.trim() || undefined,
                    redirect_uri: ssoRedirectUri.trim(),
                    require_login: ssoRequireLogin,
                  })
                  setAuthStatus(res)
                  setSsoClientId('')
                  setSsoClientSecret('')
                  toast.success('Google SSO settings saved.')
                } catch (e) {
                  toast.error(e instanceof Error ? e.message : 'Save failed')
                } finally {
                  setSaving(false)
                }
              }}
            >
              <Save className="h-3.5 w-3.5 mr-1.5" />
              Save Google SSO Settings
            </Button>
            {authStatus?.google_configured && (
              <Button
                size="sm"
                variant="outline"
                onClick={async () => {
                  const res = await api.updateGoogleAuthConfig({ clear_credentials: true, require_login: false })
                  setAuthStatus(res)
                  setSsoRequireLogin(false)
                  toast.success('Google SSO credentials cleared.')
                }}
              >
                Clear Credentials
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
