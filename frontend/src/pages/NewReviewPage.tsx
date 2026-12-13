import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  AlertTriangle,
  Bot,
  CheckCircle2,
  CloudUpload,
  Download,
  ExternalLink,
  FileText,
  FlaskConical,
  Loader2,
  Play,
  ShieldAlert,
  Trash2,
  Upload,
} from 'lucide-react'
import { toast } from 'sonner'
import { PdfViewer } from '@/components/PdfViewer'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Progress } from '@/components/ui/progress'
import { Textarea } from '@/components/ui/textarea'
import { api, formatBytes } from '@/lib/api'
import { cn } from '@/lib/utils'
import type { AgentInfo, ChecklistItem, DrawingInfo, LibraryDocument, ReviewDetail, ReviewQuotaInfo } from '@/types/api'

export function NewReviewPage() {
  const navigate = useNavigate()
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Step 1: Drawing Upload
  const [drawing, setDrawing] = useState<DrawingInfo | null>(null)
  const [uploading, setUploading] = useState(false)

  // Step 2: Drawing Information
  const [options, setOptions] = useState<Record<string, string[]>>({})
  const [form, setForm] = useState({
    product: '',
    platform: '',
    part_category: '',
    part_description: '',
    supplier: '',
    project: '',
    drawing_number: '',
    drawing_revision: '',
    review_date: new Date().toISOString().slice(0, 10),
    reviewer: '',
  })
  const [saveOptions, setSaveOptions] = useState(true)

  // Step 3: References & Checklists
  const [standards, setStandards] = useState<LibraryDocument[]>([])
  const [references, setReferences] = useState<LibraryDocument[]>([])
  const [checklists, setChecklists] = useState<ChecklistItem[]>([])
  const [selectedStandards, setSelectedStandards] = useState<number[]>([])
  const [selectedReferences, setSelectedReferences] = useState<number[]>([])
  const [selectedChecklists, setSelectedChecklists] = useState<number[]>([])
  const [autoInclude, setAutoInclude] = useState(true)

  // Step 4: AI Agent
  const [agents, setAgents] = useState<AgentInfo[]>([])
  const [provider, setProvider] = useState<'gemini' | 'azure'>('gemini')
  const [aiMode, setAiMode] = useState<'ai' | 'rules_only' | 'test_mode'>('ai')

  // Step 5: Execution Progress & 5-review quota
  const [activeReview, setActiveReview] = useState<ReviewDetail | null>(null)
  const [starting, setStarting] = useState(false)
  const [quota, setQuota] = useState<ReviewQuotaInfo | null>(null)
  const [limitOpen, setLimitOpen] = useState(false)

  const refreshQuota = () => {
    api.reviewQuota().then(setQuota).catch(() => {})
  }

  useEffect(() => {
    Promise.all([
      api.metadataOptions(),
      api.listDocuments({ library: 'standard' }),
      api.listDocuments({ library: 'reference' }),
      api.listChecklists(),
      api.listAgents(),
      api.getSettings(),
      api.reviewQuota(),
      api.authMe(),
    ])
      .then(([opts, stds, refs, cls, ags, cfg, q, auth]) => {
        setOptions(opts)
        setStandards(stds)
        setReferences(refs)
        setChecklists(cls)
        setAgents(ags)
        setQuota(q)
        const def = ags.find((a) => a.is_default) || ags[0]
        if (def) setProvider(def.provider)
        const defaultReviewer =
          (auth.authenticated && auth.user ? auth.user.name || auth.user.email : '') ||
          cfg.settings.general.default_reviewer
        if (defaultReviewer) {
          setForm((f) => ({ ...f, reviewer: f.reviewer || defaultReviewer }))
        }
      })
      .catch((e) => toast.error(e.message))
  }, [])

  // Poll active processing review
  useEffect(() => {
    if (!activeReview || activeReview.status !== 'processing') return
    const timer = window.setInterval(async () => {
      try {
        const updated = await api.getReview(activeReview.id)
        setActiveReview(updated)
        if (updated.status === 'completed') {
          window.clearInterval(timer)
          toast.success('Drawing review completed!')
          navigate(`/reviews/${updated.id}`)
        } else if (updated.status === 'failed') {
          window.clearInterval(timer)
          toast.error('Drawing review failed. See error details below.')
        }
      } catch (e) {
        window.clearInterval(timer)
        toast.error(e instanceof Error ? e.message : 'Lost connection while polling review status.')
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [activeReview?.id, activeReview?.status, navigate])

  const handleFile = async (file?: File) => {
    if (!file) return
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      toast.error('Please upload a mechanical drawing in PDF format.')
      return
    }
    setUploading(true)
    try {
      const uploaded = await api.uploadDrawing(file)
      setDrawing(uploaded)
      toast.success(`Uploaded ${uploaded.file_name} (${uploaded.page_count} page${uploaded.page_count === 1 ? '' : 's'}).`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  const removeDrawing = async () => {
    if (!drawing) return
    try {
      await api.deleteDrawing(drawing.id)
    } catch {
      // ignore cleanup errors
    }
    setDrawing(null)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  const toggleId = (list: number[], id: number, setter: (v: number[]) => void) => {
    setter(list.includes(id) ? list.filter((x) => x !== id) : [...list, id])
  }

  const selectedAgent = agents.find((a) => a.provider === provider)

  const handleStartReview = async (autoDeleteOldest = false) => {
    if (!drawing) {
      toast.error('Upload a PDF mechanical drawing first.')
      return
    }
    if (aiMode === 'ai' && selectedAgent && (!selectedAgent.enabled || !selectedAgent.has_api_key)) {
      toast.error(
        `${selectedAgent.display_name} is not enabled or has no API key configured. Configure it in AI Agent Settings, or select Offline Rules-Only / Test Mode.`,
      )
      return
    }
    if (quota?.full && !autoDeleteOldest) {
      setLimitOpen(true)
      return
    }
    setStarting(true)
    try {
      const created = await api.createReview({
        drawing_id: drawing.id,
        ...form,
        selected_standard_ids: selectedStandards,
        selected_reference_ids: selectedReferences,
        selected_checklist_ids: selectedChecklists,
        auto_include_applicable: autoInclude,
        provider,
        ai_mode: aiMode,
        save_options: saveOptions,
        auto_delete_oldest: autoDeleteOldest,
      })
      setLimitOpen(false)
      refreshQuota()
      const started = await api.startReview(created.id, { provider, ai_mode: aiMode })
      setActiveReview(started)
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Failed to start review'
      if (msg.includes('REVIEW_LIMIT_REACHED') || msg.includes('limit reached')) {
        refreshQuota()
        setLimitOpen(true)
      } else {
        toast.error(msg)
      }
    } finally {
      setStarting(false)
    }
  }

  const handleDeleteContainer = async (id: number) => {
    try {
      await api.deleteReview(id)
      toast.success('Review container permanently deleted.')
      const updated = await api.reviewQuota()
      setQuota(updated)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to delete review')
    }
  }

  return (
    <div className="p-6 space-y-6 max-w-[1440px] w-full mx-auto">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">New Mechanical Drawing Review</h1>
          <p className="text-sm text-muted-foreground">
            Upload a supplier drawing PDF, specify engineering context & references, select your AI agent, and start analysis.
          </p>
        </div>
        {quota && (
          <div className="flex items-center gap-2">
            <Badge variant={quota.full ? 'destructive' : 'secondary'} className="text-xs px-2.5 py-1">
              Review Containers: {quota.used} / {quota.limit} used
            </Badge>
            {quota.full && (
              <Button size="sm" variant="outline" onClick={() => setLimitOpen(true)}>
                Manage Slots
              </Button>
            )}
          </div>
        )}
      </div>

      {quota?.full && (
        <Alert variant="destructive">
          <AlertTriangle className="h-4 w-4" />
          <AlertTitle className="text-xs font-semibold">
            Review Container Limit Reached ({quota.used} / {quota.limit} Maximum)
          </AlertTitle>
          <AlertDescription className="text-xs flex flex-wrap items-center justify-between gap-2">
            <span>
              Each user can keep up to {quota.limit} review containers. Export a PDF report (with embedded drawing pictures)
              and permanently delete an existing review, or upload a new drawing revision directly inside an existing review container.
            </span>
            <Button size="sm" variant="outline" className="bg-background" onClick={() => setLimitOpen(true)}>
              Export / Free a Slot
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {/* Processing / Error Banner */}
      {activeReview && (
        <Card className={activeReview.status === 'failed' ? 'border-red-300 bg-red-50/40 dark:bg-red-950/20' : 'border-blue-300'}>
          <CardHeader className="pb-2">
            <CardTitle className="text-base flex items-center gap-2">
              {activeReview.status === 'processing' && <Loader2 className="h-4 w-4 animate-spin text-primary" />}
              {activeReview.status === 'failed' && <AlertCircle className="h-4 w-4 text-red-600" />}
              {activeReview.status === 'completed' && <CheckCircle2 className="h-4 w-4 text-emerald-600" />}
              {activeReview.status === 'processing'
                ? 'Analysing Mechanical Drawing...'
                : activeReview.status === 'failed'
                  ? 'Review Processing Failed'
                  : 'Review Complete'}
            </CardTitle>
            <CardDescription>{activeReview.progress_message}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <Progress value={activeReview.progress} />
            {activeReview.error && (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertTitle>Error</AlertTitle>
                <AlertDescription>{activeReview.error}</AlertDescription>
              </Alert>
            )}
            {activeReview.run_log?.length > 0 && (
              <div className="bg-muted/60 rounded p-2.5 text-xs font-mono space-y-1 max-h-36 overflow-y-auto">
                {activeReview.run_log.map((l, i) => (
                  <div key={i} className="text-muted-foreground">
                    [{l.progress}%] {l.message}
                  </div>
                ))}
              </div>
            )}
            {activeReview.status === 'failed' && (
              <div className="flex gap-2">
                <Button size="sm" onClick={() => api.startReview(activeReview.id, { provider, ai_mode: aiMode }).then(setActiveReview)}>
                  Retry with Selected Settings
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => api.startReview(activeReview.id, { provider: 'rules_only', ai_mode: 'rules_only' }).then(setActiveReview)}
                >
                  Run Offline Deterministic Rules Only
                </Button>
                <Link to="/agents">
                  <Button size="sm" variant="ghost">
                    Check AI Agent Settings
                  </Button>
                </Link>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Step 1: Upload Drawing */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="text-base">Step 1: Upload Supplier Mechanical Drawing (PDF)</CardTitle>
              <CardDescription>
                Uploading stores the PDF locally only — nothing is sent to any AI provider until you click Start AI Review.
              </CardDescription>
            </div>
            {drawing && (
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" onClick={() => fileInputRef.current?.click()}>
                  <Upload className="h-3.5 w-3.5 mr-1.5" />
                  Replace PDF
                </Button>
                <Button variant="outline" size="sm" onClick={removeDrawing}>
                  <Trash2 className="h-3.5 w-3.5 mr-1.5" />
                  Remove
                </Button>
              </div>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            className="hidden"
            onChange={(e) => handleFile(e.target.files?.[0])}
          />
          {!drawing ? (
            <div
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault()
                handleFile(e.dataTransfer.files?.[0])
              }}
              onClick={() => fileInputRef.current?.click()}
              className="border-2 border-dashed rounded-lg p-10 text-center cursor-pointer hover:bg-secondary/50 transition-colors"
            >
              {uploading ? (
                <Loader2 className="h-8 w-8 mx-auto animate-spin text-primary" />
              ) : (
                <CloudUpload className="h-8 w-8 mx-auto text-muted-foreground" />
              )}
              <div className="mt-2 text-sm font-medium">
                {uploading ? 'Validating PDF...' : 'Drop a supplier PDF drawing here, or click to browse'}
              </div>
              <div className="text-xs text-muted-foreground mt-1">
                Supports digital vector PDFs, scanned drawings (local OCR fallback), multi-page and large sheets.
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-4 text-xs bg-secondary/60 rounded-md px-3.5 py-2.5 border">
                <span className="flex items-center gap-1.5 font-medium text-foreground">
                  <FileText className="h-4 w-4 text-primary" />
                  {drawing.file_name}
                </span>
                <span className="text-muted-foreground">Size: {formatBytes(drawing.file_size)}</span>
                <span className="text-muted-foreground">
                  Pages: <strong>{drawing.page_count}</strong>
                </span>
                {drawing.page_sizes?.[0] && (
                  <span className="text-muted-foreground">
                    Sheet 1: {Math.round(drawing.page_sizes[0].width_pt * 0.3528)} ×{' '}
                    {Math.round(drawing.page_sizes[0].height_pt * 0.3528)} mm
                  </span>
                )}
              </div>
              <PdfViewer
                pageCount={drawing.page_count}
                pageUrl={(p, dpi) => api.drawingPageUrl(drawing.id, p, dpi)}
                downloadUrl={api.drawingFileUrl(drawing.id)}
                fileName={drawing.file_name}
                className="h-[460px]"
              />
            </div>
          )}
        </CardContent>
      </Card>

      {/* Step 2: Drawing Information */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Step 2: Drawing & Project Information</CardTitle>
          <CardDescription>
            Specify product, machine platform, and part category so the system retrieves only applicable standards and rules.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {[
              { key: 'product', label: 'Product', list: 'opt-product', placeholder: 'e.g. Wafer Prober WP-300' },
              { key: 'platform', label: 'Machine Platform', list: 'opt-platform', placeholder: 'e.g. 300mm Vacuum Platform' },
              { key: 'part_category', label: 'Part Category', list: 'opt-part_category', placeholder: 'e.g. Mounting Plate' },
              { key: 'supplier', label: 'Supplier', list: 'opt-supplier', placeholder: 'Supplier name' },
              { key: 'project', label: 'Project Name', list: 'opt-project', placeholder: 'Project code / name' },
              { key: 'drawing_number', label: 'Drawing Number', list: undefined, placeholder: 'Auto-detected if blank' },
              { key: 'drawing_revision', label: 'Drawing Revision', list: undefined, placeholder: 'e.g. A, B, 01' },
              { key: 'review_date', label: 'Review Date', list: undefined, type: 'date' },
              { key: 'reviewer', label: 'Reviewer', list: 'opt-reviewer', placeholder: 'Engineer name' },
            ].map((f) => (
              <div key={f.key} className="space-y-1.5">
                <Label htmlFor={`field-${f.key}`} className="text-xs">
                  {f.label}
                </Label>
                <Input
                  id={`field-${f.key}`}
                  type={f.type ?? 'text'}
                  list={f.list}
                  placeholder={f.placeholder}
                  value={form[f.key as keyof typeof form]}
                  onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
                />
                {f.list && (
                  <datalist id={f.list}>
                    {(options[f.key] ?? []).map((v) => (
                      <option key={v} value={v} />
                    ))}
                  </datalist>
                )}
              </div>
            ))}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="part_description" className="text-xs">
              Part Description / Functional Notes
            </Label>
            <Textarea
              id="part_description"
              rows={2}
              placeholder="Brief functional role, mating interfaces, cleanroom or vacuum requirements..."
              value={form.part_description}
              onChange={(e) => setForm({ ...form, part_description: e.target.value })}
            />
          </div>
          <label className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
            <Checkbox checked={saveOptions} onCheckedChange={(v) => setSaveOptions(Boolean(v))} />
            Save frequently used selections (Product, Platform, Part Category, Supplier, Project, Reviewer) for future reviews
          </label>
        </CardContent>
      </Card>

      {/* Step 3: Engineering References */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Step 3: Select Applicable Engineering References</CardTitle>
          <CardDescription>
            Choose standards, previous approved project drawings (reference only), and engineering checklists.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <label className="flex items-center gap-2 text-xs cursor-pointer">
            <Checkbox checked={autoInclude} onCheckedChange={(v) => setAutoInclude(Boolean(v))} />
            Automatically include standards & active rules whose metadata matches the selected Product / Platform / Part Category
          </label>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            {/* Standards */}
            <div className="border rounded-md p-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold">Engineering Standards ({selectedStandards.length} selected)</span>
                <Link to="/standards" className="text-[11px] text-primary hover:underline">
                  Manage
                </Link>
              </div>
              <div className="space-y-1.5 max-h-52 overflow-y-auto pr-1">
                {standards.length === 0 ? (
                  <p className="text-xs text-muted-foreground py-3">No standards uploaded yet.</p>
                ) : (
                  standards.map((doc) => (
                    <label
                      key={doc.id}
                      className="flex items-start gap-2 p-2 rounded hover:bg-secondary/60 cursor-pointer text-xs border border-transparent hover:border-border"
                    >
                      <Checkbox
                        checked={selectedStandards.includes(doc.id)}
                        onCheckedChange={() => toggleId(selectedStandards, doc.id, setSelectedStandards)}
                        className="mt-0.5"
                      />
                      <div className="min-w-0">
                        <div className="font-medium truncate">
                          {doc.doc_number ? `${doc.doc_number} — ` : ''}
                          {doc.title}
                        </div>
                        <div className="text-[11px] text-muted-foreground truncate">
                          Rev {doc.revision || '—'} • {doc.part_category || doc.category || 'General'}
                        </div>
                      </div>
                    </label>
                  ))
                )}
              </div>
            </div>

            {/* Reference Drawings */}
            <div className="border rounded-md p-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold">Previous Project Drawings ({selectedReferences.length} selected)</span>
                <Link to="/references" className="text-[11px] text-primary hover:underline">
                  Manage
                </Link>
              </div>
              <div className="space-y-1.5 max-h-52 overflow-y-auto pr-1">
                {references.length === 0 ? (
                  <p className="text-xs text-muted-foreground py-3">No reference drawings uploaded yet.</p>
                ) : (
                  references.map((doc) => (
                    <label
                      key={doc.id}
                      className="flex items-start gap-2 p-2 rounded hover:bg-secondary/60 cursor-pointer text-xs border border-transparent hover:border-border"
                    >
                      <Checkbox
                        checked={selectedReferences.includes(doc.id)}
                        onCheckedChange={() => toggleId(selectedReferences, doc.id, setSelectedReferences)}
                        className="mt-0.5"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-medium truncate">{doc.drawing_number || doc.title}</span>
                          {doc.approval_status && (
                            <Badge variant="outline" className="text-[10px] py-0">
                              {doc.approval_status}
                            </Badge>
                          )}
                        </div>
                        <div className="text-[11px] text-muted-foreground truncate">
                          Rev {doc.revision || '—'} • {doc.project || doc.part_category || 'Reference'}
                        </div>
                      </div>
                    </label>
                  ))
                )}
              </div>
            </div>

            {/* Checklists */}
            <div className="border rounded-md p-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold">Engineering Checklists ({selectedChecklists.length} selected)</span>
                <Link to="/rules" className="text-[11px] text-primary hover:underline">
                  Manage
                </Link>
              </div>
              <div className="space-y-1.5 max-h-52 overflow-y-auto pr-1">
                {checklists.length === 0 ? (
                  <p className="text-xs text-muted-foreground py-3">No checklists created yet.</p>
                ) : (
                  checklists.map((cl) => (
                    <label
                      key={cl.id}
                      className="flex items-start gap-2 p-2 rounded hover:bg-secondary/60 cursor-pointer text-xs border border-transparent hover:border-border"
                    >
                      <Checkbox
                        checked={selectedChecklists.includes(cl.id)}
                        onCheckedChange={() => toggleId(selectedChecklists, cl.id, setSelectedChecklists)}
                        className="mt-0.5"
                      />
                      <div className="min-w-0">
                        <div className="font-medium truncate">{cl.name}</div>
                        <div className="text-[11px] text-muted-foreground">
                          {cl.rule_ids.length} rules • {cl.part_category || 'General'}
                        </div>
                      </div>
                    </label>
                  ))
                )}
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Step 4: Select AI Agent */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="text-base">Step 4: Select AI Reviewing Agent & Analysis Mode</CardTitle>
              <CardDescription>
                Switch between Gemini and Azure AI (Copilot) without changing the review workflow. No silent fallback occurs if an API fails.
              </CardDescription>
            </div>
            <Link to="/agents">
              <Button variant="outline" size="sm">
                Configure API Keys
              </Button>
            </Link>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {/* Analysis Mode Selector */}
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              variant={aiMode === 'ai' ? 'default' : 'outline'}
              onClick={() => setAiMode('ai')}
            >
              <Bot className="h-3.5 w-3.5 mr-1.5" />
              Cloud AI + Deterministic Rules
            </Button>
            <Button
              type="button"
              size="sm"
              variant={aiMode === 'rules_only' ? 'default' : 'outline'}
              onClick={() => setAiMode('rules_only')}
            >
              <ShieldAlert className="h-3.5 w-3.5 mr-1.5" />
              Offline Rules & Extraction Only (No Cloud AI)
            </Button>
            <Button
              type="button"
              size="sm"
              variant={aiMode === 'test_mode' ? 'default' : 'outline'}
              onClick={() => setAiMode('test_mode')}
            >
              <FlaskConical className="h-3.5 w-3.5 mr-1.5" />
              Local Test Mode (Simulated AI — No API Key)
            </Button>
          </div>

          {aiMode === 'ai' && (
            <>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {agents.map((ag) => {
                  const active = provider === ag.provider
                  const ready = ag.enabled && ag.has_api_key && Boolean(ag.model)
                  return (
                    <button
                      key={ag.provider}
                      type="button"
                      onClick={() => setProvider(ag.provider)}
                      className={cn(
                        'text-left p-3.5 rounded-md border transition-all cursor-pointer space-y-1.5',
                        active ? 'border-primary ring-1 ring-primary bg-primary/5' : 'hover:bg-secondary/50',
                      )}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-sm">{ag.display_name}</span>
                        <Badge variant={ready ? 'default' : 'secondary'} className="text-[10px]">
                          {ready ? 'Ready' : ag.has_api_key ? 'Disabled' : 'Not Configured'}
                        </Badge>
                      </div>
                      {ag.tier_badge && (
                        <div className="text-[11px] font-medium text-primary">{ag.tier_badge}</div>
                      )}
                      <div className="text-xs text-muted-foreground font-mono truncate">
                        Model: {ag.model || '(not set)'}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {ag.capabilities?.vision ? 'Multimodal (images + extracted text)' : 'Text-only (local PDF/OCR extraction)'}
                      </div>
                    </button>
                  )
                })}
              </div>
              <Alert>
                <AlertCircle className="h-4 w-4" />
                <AlertTitle className="text-xs font-semibold">Cloud AI Data Transmission Notice</AlertTitle>
                <AlertDescription className="text-xs">
                  Your drawing library and review database remain stored locally in SQLite, but selecting Cloud AI sends the
                  necessary drawing text/rendered pages and selected standard excerpts to{' '}
                  <strong>{selectedAgent?.display_name ?? provider}</strong> for analysis. Use Offline Rules-Only mode if drawing
                  content must not leave your workstation.
                </AlertDescription>
              </Alert>
            </>
          )}

          {aiMode === 'test_mode' && (
            <Alert>
              <FlaskConical className="h-4 w-4" />
              <AlertTitle className="text-xs font-semibold">Clearly Labelled Local Test Mode</AlertTitle>
              <AlertDescription className="text-xs">
                Runs full local PDF extraction, RAG retrieval, reference comparison, and real deterministic rule calculations,
                plus clearly marked <code>[TEST MODE]</code> simulated AI observations without invoking an external API.
              </AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>

      {/* Step 5: Start Review */}
      <div className="flex items-center justify-between border-t pt-4">
        <div className="text-xs text-muted-foreground">
          {drawing
            ? `Ready to review ${drawing.file_name} (${drawing.page_count} page${drawing.page_count === 1 ? '' : 's'})`
            : 'Upload a PDF drawing in Step 1 to enable review.'}
        </div>
        <Button
          size="lg"
          disabled={!drawing || starting || activeReview?.status === 'processing'}
          onClick={() => handleStartReview(false)}
        >
          {starting || activeReview?.status === 'processing' ? (
            <Loader2 className="h-4 w-4 mr-2 animate-spin" />
          ) : (
            <Play className="h-4 w-4 mr-2" />
          )}
          Start AI Review
        </Button>
      </div>

      {/* 5-Review Container Limit Dialog */}
      <Dialog open={limitOpen} onOpenChange={setLimitOpen}>
        <DialogContent className="max-w-2xl max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Review Container Limit Reached ({quota?.used ?? 5} / {quota?.limit ?? 5})</DialogTitle>
            <DialogDescription className="text-xs">
              To keep local storage tidy, you can maintain up to {quota?.limit ?? 5} review containers at a time.
              Before permanently deleting an older review, export its visual PDF report (which embeds annotated drawing images).
              If you are reviewing an updated revision of an existing drawing, open that review and click <strong>Upload New Revision</strong> instead.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2 py-2 text-xs">
            {(quota?.reviews ?? []).map((r) => (
              <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 border rounded-md p-2.5">
                <div className="min-w-0">
                  <div className="font-semibold truncate">
                    #{r.id} — {r.drawing_number || r.file_name}
                    {r.drawing_revision ? ` Rev ${r.drawing_revision}` : ''}
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    {r.review_date} • {r.supplier || '—'} • {r.final_decision || 'Pending decision'}
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <Link to={`/reviews/${r.id}`} onClick={() => setLimitOpen(false)}>
                    <Button variant="outline" size="sm" className="h-7 px-2 text-xs">
                      <ExternalLink className="h-3 w-3 mr-1" />
                      Open / Link Rev
                    </Button>
                  </Link>
                  <a href={api.reportDownloadUrl(r.id)} target="_blank" rel="noreferrer">
                    <Button variant="outline" size="sm" className="h-7 px-2 text-xs">
                      <Download className="h-3 w-3 mr-1" />
                      Export PDF
                    </Button>
                  </a>
                  <Button
                    variant="destructive"
                    size="sm"
                    className="h-7 px-2 text-xs"
                    onClick={() => handleDeleteContainer(r.id)}
                  >
                    <Trash2 className="h-3 w-3 mr-1" />
                    Delete
                  </Button>
                </div>
              </div>
            ))}
          </div>
          <DialogFooter className="flex-wrap gap-2">
            <Button variant="outline" onClick={() => setLimitOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              disabled={starting}
              onClick={() => handleStartReview(true)}
            >
              Permanently Delete Oldest (#{quota?.oldest_review_id}) & Start Review
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
