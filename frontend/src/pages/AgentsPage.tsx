import { useEffect, useState } from 'react'
import { AlertCircle, CheckCircle2, ExternalLink, KeyRound, Loader2, PlugZap, Shield, Star, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api } from '@/lib/api'
import type { AgentInfo } from '@/types/api'

export function AgentsPage() {
  const [agents, setAgents] = useState<AgentInfo[]>([])
  const [loading, setLoading] = useState(true)

  const load = () => {
    api
      .listAgents()
      .then(setAgents)
      .catch((e) => toast.error(e.message))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [])

  if (loading && agents.length === 0) {
    return <div className="p-6 text-sm text-muted-foreground">Loading AI Agent settings...</div>
  }

  return (
    <div className="p-6 space-y-6 max-w-[1440px] w-full mx-auto">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">AI Agent Settings</h1>
        <p className="text-sm text-muted-foreground">
          Configure Google Gemini (Free Tier / Personal Testing) and Microsoft Azure AI (Copilot) (Company Production) behind one unified review interface. Switch agents anytime without changing the workflow.
        </p>
      </div>

      {/* Security & Cloud Disclosure */}
      <Alert>
        <Shield className="h-4 w-4" />
        <AlertTitle className="text-xs font-semibold">Credential Security & Cloud Processing Disclosure</AlertTitle>
        <AlertDescription className="text-xs">
          API keys are stored exclusively on the Python backend in Windows Credential Manager (never in browser localStorage
          or frontend code). When you run a Cloud AI review, the required drawing text/rendered images and retrieved standard
          excerpts are sent to the selected AI provider. The system never silently falls back to another provider if an API call fails.
        </AlertDescription>
      </Alert>

      {/* Summary Table */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">Integrated AI Providers</CardTitle>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>AI Agent</TableHead>
                <TableHead>Recommended Use / Tier</TableHead>
                <TableHead>Configuration</TableHead>
                <TableHead>Model / Deployment</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {agents.map((a) => (
                <TableRow key={a.provider}>
                  <TableCell className="font-medium">
                    <div className="flex items-center gap-2">
                      {a.display_name}
                      {a.is_default && (
                        <Badge variant="default" className="text-[10px]">
                          Default
                        </Badge>
                      )}
                    </div>
                  </TableCell>
                  <TableCell className="text-xs max-w-[260px]">
                    <Badge
                      variant={a.provider === 'azure' ? 'default' : 'secondary'}
                      className="text-[10px] mb-1"
                    >
                      {a.tier_badge || 'Configurable'}
                    </Badge>
                    <div className="text-[11px] text-muted-foreground leading-snug">{a.free_tier_status}</div>
                  </TableCell>
                  <TableCell className="text-xs text-muted-foreground">
                    {a.provider === 'azure' ? 'Endpoint, deployment & API key' : 'API key & model'}
                    {a.has_api_key ? ` (${a.api_key_masked} via ${a.api_key_source})` : ' — No key saved'}
                  </TableCell>
                  <TableCell className="text-xs font-mono">
                    <div>{a.model || '—'}</div>
                    <div className="text-[10px] text-muted-foreground font-sans">
                      {a.capabilities?.vision ? 'Vision + Text' : 'Text-only (local PDF/OCR)'}
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-1.5">
                      <Badge
                        variant={
                          a.last_status === 'connected'
                            ? 'default'
                            : a.last_status === 'error'
                              ? 'destructive'
                              : 'secondary'
                        }
                        className="text-[10px] capitalize"
                      >
                        {a.last_status}
                      </Badge>
                      {!a.enabled && (
                        <Badge variant="outline" className="text-[10px]">
                          Disabled
                        </Badge>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* Individual Agent Configuration Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {agents.map((agent) => (
          <AgentCard key={agent.provider} agent={agent} onSaved={load} />
        ))}
      </div>
    </div>
  )
}

function AgentCard({ agent, onSaved }: { agent: AgentInfo; onSaved: () => void }) {
  const [enabled, setEnabled] = useState(agent.enabled)
  const [model, setModel] = useState(agent.model)
  const [endpoint, setEndpoint] = useState(agent.endpoint)
  const [apiStyle, setApiStyle] = useState(agent.api_style || 'azure_openai')
  const [apiVersion, setApiVersion] = useState(agent.api_version || '2024-10-21')
  const [supportsVision, setSupportsVision] = useState(agent.supports_vision)
  const [apiKey, setApiKey] = useState('')
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string; models?: string[] } | null>(null)

  useEffect(() => {
    setEnabled(agent.enabled)
    setModel(agent.model)
    setEndpoint(agent.endpoint)
    setApiStyle(agent.api_style || 'azure_openai')
    setApiVersion(agent.api_version || '2024-10-21')
    setSupportsVision(agent.supports_vision)
  }, [agent])

  const save = async (clearKey = false) => {
    setSaving(true)
    try {
      await api.updateAgent(agent.provider, {
        enabled,
        model,
        endpoint: agent.provider === 'azure' ? endpoint : undefined,
        api_style: agent.provider === 'azure' ? apiStyle : undefined,
        api_version: agent.provider === 'azure' ? apiVersion : undefined,
        supports_vision: agent.provider !== 'gemini' ? supportsVision : true,
        api_key: apiKey.trim() || undefined,
        clear_api_key: clearKey,
      })
      setApiKey('')
      toast.success(clearKey ? `${agent.display_name} API key cleared.` : `${agent.display_name} settings saved.`)
      onSaved()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  const test = async () => {
    // Save unsaved changes first if user entered a key or changed model
    if (apiKey.trim() || model !== agent.model || endpoint !== agent.endpoint) {
      await save(false)
    }
    setTesting(true)
    setTestResult(null)
    try {
      const res = await api.testAgent(agent.provider)
      setTestResult(res)
      if (res.ok) toast.success(`${agent.display_name}: ${res.message}`)
      else toast.error(`${agent.display_name}: ${res.message}`)
      onSaved()
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Connection test failed'
      setTestResult({ ok: false, message: msg })
      toast.error(msg)
    } finally {
      setTesting(false)
    }
  }

  const setDefault = async () => {
    try {
      await api.setDefaultAgent(agent.provider)
      toast.success(`${agent.display_name} set as default reviewing agent.`)
      onSaved()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to set default')
    }
  }

  const availableModels = Array.from(new Set([...(agent.suggested_models || []), ...(testResult?.models || [])]))

  return (
    <Card className="flex flex-col">
      <CardHeader className="pb-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <CardTitle className="text-base">{agent.display_name}</CardTitle>
            <CardDescription className="text-xs mt-0.5 flex items-center gap-1.5 flex-wrap">
              <span>{agent.vendor}</span>
              {agent.tier_badge && (
                <Badge variant={agent.provider === 'azure' ? 'default' : 'secondary'} className="text-[10px]">
                  {agent.tier_badge}
                </Badge>
              )}
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <Label className="text-xs text-muted-foreground">Enabled</Label>
            <Switch checked={enabled} onCheckedChange={setEnabled} />
          </div>
        </div>
        <p className="text-xs text-muted-foreground pt-1 leading-relaxed">{agent.description}</p>
        {agent.usage_remark && (
          <div
            className={
              agent.provider === 'azure'
                ? 'mt-2 p-2 rounded border border-blue-200 bg-blue-50/70 text-blue-900 dark:bg-blue-950/30 dark:border-blue-800 dark:text-blue-200 text-[11px] leading-snug'
                : 'mt-2 p-2 rounded border border-amber-200 bg-amber-50/70 text-amber-900 dark:bg-amber-950/30 dark:border-amber-800 dark:text-amber-200 text-[11px] leading-snug'
            }
          >
            <strong>Usage Remark:</strong> {agent.usage_remark}
          </div>
        )}
      </CardHeader>

      <CardContent className="space-y-3 text-xs flex-1 flex flex-col">
        {agent.provider === 'azure' && (
          <>
            <div className="space-y-1">
              <Label className="text-xs">Azure Endpoint URL</Label>
              <Input
                placeholder="https://<resource>.openai.azure.com"
                value={endpoint}
                onChange={(e) => setEndpoint(e.target.value)}
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <Label className="text-xs">API Style</Label>
                <Select value={apiStyle} onValueChange={setApiStyle}>
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="azure_openai">Azure OpenAI Deployment</SelectItem>
                    <SelectItem value="openai_v1">Azure OpenAI v1</SelectItem>
                    <SelectItem value="foundry_models">AI Foundry Inference</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label className="text-xs">API Version</Label>
                <Input className="h-8 text-xs" value={apiVersion} onChange={(e) => setApiVersion(e.target.value)} />
              </div>
            </div>
          </>
        )}

        <div className="space-y-1">
          <div className="flex items-center justify-between">
            <Label className="text-xs">{agent.provider === 'azure' ? 'Deployment / Model Name' : 'Model'}</Label>
            {agent.key_url && (
              <a
                href={agent.key_url}
                target="_blank"
                rel="noreferrer"
                className="text-[11px] text-primary hover:underline flex items-center gap-0.5"
              >
                Portal <ExternalLink className="h-2.5 w-2.5" />
              </a>
            )}
          </div>
          <Input
            placeholder={agent.provider === 'azure' ? 'e.g. gpt-4o-deployment' : 'Model identifier'}
            list={`models-${agent.provider}`}
            value={model}
            onChange={(e) => setModel(e.target.value)}
          />
          {availableModels.length > 0 && (
            <datalist id={`models-${agent.provider}`}>
              {availableModels.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
          )}
        </div>

        <div className="space-y-1">
          <div className="flex items-center justify-between">
            <Label className="text-xs flex items-center gap-1">
              <KeyRound className="h-3 w-3" />
              API Key
            </Label>
            {agent.has_api_key && (
              <span className="text-[11px] text-emerald-700 dark:text-emerald-400 font-mono">
                Saved ({agent.api_key_masked})
              </span>
            )}
          </div>
          <div className="flex gap-1.5">
            <Input
              type="password"
              placeholder={agent.has_api_key ? 'Enter new key to replace...' : 'Paste API key...'}
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
            />
            {agent.has_api_key && (
              <Button variant="outline" size="icon" title="Remove stored API key" onClick={() => save(true)}>
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            )}
          </div>
        </div>

        {agent.provider !== 'gemini' && (
          <div className="flex items-center justify-between border rounded p-2">
            <div>
              <div className="font-medium">Model supports image vision</div>
              <div className="text-[10px] text-muted-foreground">
                Enable only if this model/deployment accepts image inputs.
              </div>
            </div>
            <Switch checked={supportsVision} onCheckedChange={setSupportsVision} />
          </div>
        )}

        {/* Capability Notes */}
        {agent.capabilities?.notes && agent.capabilities.notes.length > 0 && (
          <div className="text-[11px] text-muted-foreground bg-muted/50 rounded p-2 space-y-0.5">
            {agent.capabilities.notes.map((n, i) => (
              <div key={i}>• {n}</div>
            ))}
          </div>
        )}

        {/* Connection Test Feedback */}
        {(testResult || agent.last_error) && (
          <div
            className={
              testResult?.ok
                ? 'p-2 rounded border border-emerald-200 bg-emerald-50 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300 text-[11px] flex items-start gap-1.5'
                : 'p-2 rounded border border-red-200 bg-red-50 text-red-800 dark:bg-red-950/40 dark:text-red-300 text-[11px] flex items-start gap-1.5'
            }
          >
            {testResult?.ok ? (
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" />
            ) : (
              <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
            )}
            <span>{testResult?.message || agent.last_error}</span>
          </div>
        )}

        {/* Actions */}
        <div className="mt-auto pt-3 flex flex-wrap gap-1.5 border-t">
          <Button size="sm" onClick={() => save(false)} disabled={saving}>
            {saving ? 'Saving...' : 'Save'}
          </Button>
          <Button size="sm" variant="outline" onClick={test} disabled={testing}>
            {testing ? <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" /> : <PlugZap className="h-3.5 w-3.5 mr-1" />}
            Test Connection
          </Button>
          {!agent.is_default && (
            <Button size="sm" variant="ghost" onClick={setDefault} className="ml-auto">
              <Star className="h-3.5 w-3.5 mr-1" />
              Set Default
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  )
}
