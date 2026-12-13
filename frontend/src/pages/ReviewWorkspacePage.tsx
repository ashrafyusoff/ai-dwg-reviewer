import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  Check,
  CheckCircle2,
  Download,
  FileCheck2,
  FileDown,
  FlaskConical,
  GitBranch,
  Loader2,
  Plus,
  RefreshCw,
  ShieldAlert,
  Upload,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import { PdfViewer, type PdfAnnotation } from '@/components/PdfViewer'
import { SeverityBadge, StatusBadge } from '@/components/StatusBadge'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Progress } from '@/components/ui/progress'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import type { AgentInfo, FindingItem, ReviewDetail, ReviewFindingStatus } from '@/types/api'

const DECISIONS = [
  'Approved',
  'Approved with comments',
  'Revision required',
  'Rejected',
  'Pending further verification',
]

export function ReviewWorkspacePage() {
  const { id } = useParams<{ id: string }>()
  const reviewId = Number(id)

  const [review, setReview] = useState<ReviewDetail | null>(null)
  const [agents, setAgents] = useState<AgentInfo[]>([])
  const [loading, setLoading] = useState(true)

  const [pdfPage, setPdfPage] = useState(1)
  const [selectedFindingId, setSelectedFindingId] = useState<number | null>(null)
  const [statusFilter, setStatusFilter] = useState<string>('ALL')
  const [categoryFilter, setCategoryFilter] = useState<string>('ALL')

  // Reviewer final decision state
  const [reviewerComments, setReviewerComments] = useState('')
  const [finalAssessment, setFinalAssessment] = useState('')
  const [finalDecision, setFinalDecision] = useState('')
  const [savingDecision, setSavingDecision] = useState(false)
  const [generatingReport, setGeneratingReport] = useState(false)

  // Re-run dialog
  const [rerunOpen, setRerunOpen] = useState(false)
  const [rerunProvider, setRerunProvider] = useState('gemini')
  const [rerunMode, setRerunMode] = useState<'ai' | 'rules_only' | 'test_mode'>('ai')

  // Upload New Revision dialog (linked to same review container)
  const [revOpen, setRevOpen] = useState(false)
  const [revFile, setRevFile] = useState<File | null>(null)
  const [revLabel, setRevLabel] = useState('')
  const [revUploading, setRevUploading] = useState(false)

  // Add manual finding dialog
  const [addOpen, setAddOpen] = useState(false)
  const [newFinding, setNewFinding] = useState({
    category: 'Dimensions',
    inspection_item: '',
    requirement: '',
    drawing_result: '',
    status: 'DOUBLE_CHECK' as ReviewFindingStatus,
    severity: 'Major',
    page: 1,
    reviewer_comment: '',
  })

  const loadReview = async () => {
    try {
      const data = await api.getReview(reviewId)
      setReview(data)
      setReviewerComments(data.reviewer_comments || '')
      setFinalAssessment(data.final_assessment || '')
      setFinalDecision(data.final_decision || '')
      if (data.provider && ['gemini', 'deepseek', 'azure'].includes(data.provider)) {
        setRerunProvider(data.provider)
      }
      setRerunMode(data.ai_mode || 'ai')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to load review')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (!Number.isFinite(reviewId)) return
    loadReview()
    api.listAgents().then(setAgents).catch(() => {})
  }, [reviewId])

  // Poll if currently processing
  useEffect(() => {
    if (!review || review.status !== 'processing') return
    const timer = window.setInterval(() => {
      api
        .getReview(reviewId)
        .then((d) => {
          setReview(d)
          if (d.status !== 'processing') window.clearInterval(timer)
        })
        .catch(() => window.clearInterval(timer))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [review?.status, reviewId])

  const annotations: PdfAnnotation[] = useMemo(() => {
    if (!review) return []
    return review.findings
      .filter((f) => f.page && f.bbox && f.bbox.length === 4)
      .map((f) => ({
        id: f.id,
        seq: f.seq,
        page: f.page!,
        bbox: f.bbox!,
        status: f.status,
        label: f.inspection_item,
      }))
  }, [review])

  const categories = useMemo(() => {
    if (!review) return []
    return Array.from(new Set(review.findings.map((f) => f.category || 'General'))).sort()
  }, [review])

  const filteredFindings = useMemo(() => {
    if (!review) return []
    return review.findings.filter((f) => {
      if (statusFilter !== 'ALL' && f.status !== statusFilter) return false
      if (categoryFilter !== 'ALL' && (f.category || 'General') !== categoryFilter) return false
      return true
    })
  }, [review, statusFilter, categoryFilter])

  const selectFinding = (f: FindingItem) => {
    setSelectedFindingId(f.id)
    if (f.page) setPdfPage(f.page)
  }

  const patchFinding = async (findingId: number, patch: Record<string, unknown>) => {
    try {
      const updated = await api.updateFinding(reviewId, findingId, patch)
      setReview((prev) =>
        prev
          ? {
              ...prev,
              findings: prev.findings.map((f) => (f.id === findingId ? updated : f)),
            }
          : prev,
      )
      // Refresh counts lazily
      api.getReview(reviewId).then(setReview).catch(() => {})
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to update finding')
    }
  }

  const saveFinalReview = async () => {
    setSavingDecision(true)
    try {
      const updated = await api.updateReview(reviewId, {
        reviewer_comments: reviewerComments,
        final_assessment: finalAssessment,
        final_decision: finalDecision,
      })
      setReview(updated)
      toast.success('Reviewer comments and final decision saved.')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSavingDecision(false)
    }
  }

  const handleGenerateReport = async () => {
    setGeneratingReport(true)
    try {
      // Save latest comments & decision first
      await api.updateReview(reviewId, {
        reviewer_comments: reviewerComments,
        final_assessment: finalAssessment,
        final_decision: finalDecision,
      })
      const res = await api.generateReport(reviewId)
      toast.success(`PDF report saved locally: ${res.file_name}`)
      await loadReview()
      window.open(res.download_url, '_blank')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Report generation failed')
    } finally {
      setGeneratingReport(false)
    }
  }

  const handleRerun = async () => {
    setRerunOpen(false)
    try {
      const started = await api.startReview(reviewId, { provider: rerunProvider, ai_mode: rerunMode })
      setReview(started)
      toast.info('Re-running drawing analysis...')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to start re-analysis')
    }
  }

  const handleUploadRevision = async () => {
    if (!revFile) {
      toast.error('Select the revised supplier PDF file.')
      return
    }
    setRevUploading(true)
    try {
      const uploaded = await api.uploadDrawing(revFile)
      const updated = await api.uploadRevision(reviewId, {
        drawing_id: uploaded.id,
        drawing_revision: revLabel.trim(),
        provider: rerunProvider,
        ai_mode: rerunMode,
        auto_start: true,
      })
      setReview(updated)
      setRevOpen(false)
      setRevFile(null)
      setRevLabel('')
      toast.success('New drawing revision linked to this container; previous revision archived.')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to upload revision')
    } finally {
      setRevUploading(false)
    }
  }

  const handleAddManualFinding = async () => {
    if (!newFinding.inspection_item.trim()) {
      toast.error('Inspection item title is required.')
      return
    }
    try {
      await api.addManualFinding(reviewId, newFinding)
      setAddOpen(false)
      setNewFinding({
        category: 'Dimensions',
        inspection_item: '',
        requirement: '',
        drawing_result: '',
        status: 'DOUBLE_CHECK',
        severity: 'Major',
        page: pdfPage,
        reviewer_comment: '',
      })
      toast.success('Manual engineering finding added.')
      loadReview()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to add finding')
    }
  }

  if (loading) {
    return <div className="p-6 text-sm text-muted-foreground">Loading drawing review workspace...</div>
  }
  if (!review) {
    return (
      <div className="p-6 space-y-3">
        <p className="text-sm text-destructive">Review not found.</p>
        <Link to="/history">
          <Button variant="outline" size="sm">
            Back to Review History
          </Button>
        </Link>
      </div>
    )
  }

  return (
    <div className="flex flex-col h-screen overflow-hidden">
      {/* Compact Enterprise Header */}
      <header className="px-5 py-3 border-b bg-card flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <Link to="/history">
            <Button variant="ghost" size="icon" className="h-8 w-8">
              <ArrowLeft className="h-4 w-4" />
            </Button>
          </Link>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-base font-semibold truncate">
                {review.drawing_number || review.file_name || `Review #${review.id}`}
                {review.drawing_revision ? ` — Rev ${review.drawing_revision}` : ''}
              </h1>
              <Badge variant="secondary" className="text-[11px]">
                <GitBranch className="h-3 w-3 mr-1" />
                Container Rev #{review.revision_seq ?? 1}
              </Badge>
              <Badge variant="outline" className="text-[11px] capitalize">
                {review.provider || '—'} / {review.model || '—'}
              </Badge>
              {review.ai_mode === 'test_mode' && (
                <Badge className="bg-amber-600 text-white text-[10px]">
                  <FlaskConical className="h-3 w-3 mr-1" />
                  TEST MODE
                </Badge>
              )}
              {review.ai_mode === 'rules_only' && (
                <Badge variant="secondary" className="text-[10px]">
                  <ShieldAlert className="h-3 w-3 mr-1" />
                  OFFLINE RULES ONLY
                </Badge>
              )}
            </div>
            <div className="text-xs text-muted-foreground truncate">
              {[review.project, review.product, review.platform, review.part_category, review.supplier]
                .filter(Boolean)
                .join(' • ') || 'Mechanical Drawing Review'}
            </div>
          </div>
        </div>

        {/* Summary Counters + Actions */}
        <div className="flex items-center gap-2 flex-wrap">
          <div className="hidden xl:flex items-center gap-1.5 mr-2 text-xs font-medium tabular-nums">
            <span className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300">
              {review.counts.pass} PASS
            </span>
            <span className="px-2 py-0.5 rounded bg-red-50 text-red-800 border border-red-200 dark:bg-red-950/60 dark:text-red-300">
              {review.counts.fail} FAIL
            </span>
            <span className="px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/60 dark:text-amber-300">
              {review.counts.double_check} DOUBLE-CHECK
            </span>
            <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200 dark:bg-slate-800 dark:text-slate-300">
              {review.counts.not_checked} NOT CHECKED
            </span>
          </div>

          <Dialog open={revOpen} onOpenChange={setRevOpen}>
            <DialogTrigger asChild>
              <Button variant="outline" size="sm" disabled={review.status === 'processing'}>
                <Upload className="h-3.5 w-3.5 mr-1.5" />
                Upload New Revision
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Upload Linked Drawing Revision</DialogTitle>
                <DialogDescription className="text-xs">
                  Links the revised PDF directly into this same review container (does not consume an extra review slot).
                  The current revision and its PDF report are archived in the Revisions tab.
                </DialogDescription>
              </DialogHeader>
              <div className="space-y-3 py-2 text-xs">
                <div className="space-y-1">
                  <Label className="text-xs">Revised Drawing PDF</Label>
                  <Input
                    type="file"
                    accept=".pdf,application/pdf"
                    onChange={(e) => setRevFile(e.target.files?.[0] ?? null)}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">New Drawing Revision Label</Label>
                  <Input
                    placeholder="e.g. C, 02, Final"
                    value={revLabel}
                    onChange={(e) => setRevLabel(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Analysis Mode</Label>
                  <Select value={rerunMode} onValueChange={(v) => setRerunMode(v as 'ai' | 'rules_only' | 'test_mode')}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="ai">Cloud AI + Deterministic Rules</SelectItem>
                      <SelectItem value="rules_only">Offline Deterministic Rules Only</SelectItem>
                      <SelectItem value="test_mode">Local Test Mode (No API Key)</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                {rerunMode === 'ai' && (
                  <div className="space-y-1">
                    <Label className="text-xs">AI Agent</Label>
                    <Select value={rerunProvider} onValueChange={setRerunProvider}>
                      <SelectTrigger><SelectValue /></SelectTrigger>
                      <SelectContent>
                        {agents.map((a) => (
                          <SelectItem key={a.provider} value={a.provider}>
                            {a.display_name} ({a.model || 'unconfigured'})
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                )}
              </div>
              <DialogFooter>
                <Button variant="outline" onClick={() => setRevOpen(false)}>Cancel</Button>
                <Button onClick={handleUploadRevision} disabled={revUploading}>
                  {revUploading ? <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" /> : <Upload className="h-3.5 w-3.5 mr-1.5" />}
                  Archive Current & Analyze Revision
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>

          <Dialog open={rerunOpen} onOpenChange={setRerunOpen}>
            <DialogTrigger asChild>
              <Button variant="outline" size="sm">
                <RefreshCw className="h-3.5 w-3.5 mr-1.5" />
                Re-run AI
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Request Another Drawing Analysis</DialogTitle>
              </DialogHeader>
              <div className="space-y-4 py-2">
                <div className="space-y-1.5">
                  <Label className="text-xs">Analysis Mode</Label>
                  <Select value={rerunMode} onValueChange={(v) => setRerunMode(v as 'ai' | 'rules_only' | 'test_mode')}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="ai">Cloud AI + Deterministic Rules</SelectItem>
                      <SelectItem value="rules_only">Offline Deterministic Rules Only</SelectItem>
                      <SelectItem value="test_mode">Local Test Mode (No API Key)</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                {rerunMode === 'ai' && (
                  <div className="space-y-1.5">
                    <Label className="text-xs">AI Agent</Label>
                    <Select value={rerunProvider} onValueChange={setRerunProvider}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {agents.map((a) => (
                          <SelectItem key={a.provider} value={a.provider}>
                            {a.display_name} ({a.model || 'unconfigured'})
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                )}
              </div>
              <DialogFooter>
                <Button variant="outline" onClick={() => setRerunOpen(false)}>
                  Cancel
                </Button>
                <Button onClick={handleRerun}>Run Analysis</Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>

          <Button size="sm" onClick={handleGenerateReport} disabled={generatingReport}>
            {generatingReport ? <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" /> : <FileDown className="h-3.5 w-3.5 mr-1.5" />}
            Generate PDF Report
          </Button>
          {review.report_exists && (
            <a href={api.reportDownloadUrl(review.id)} target="_blank" rel="noreferrer">
              <Button variant="outline" size="sm" title="Download latest stored PDF report">
                <Download className="h-3.5 w-3.5" />
              </Button>
            </a>
          )}
        </div>
      </header>

      {/* Processing / Error State */}
      {review.status === 'processing' && (
        <div className="px-5 py-3 bg-blue-50 dark:bg-blue-950/30 border-b space-y-2 shrink-0">
          <div className="flex items-center justify-between text-xs font-medium">
            <span className="flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              {review.progress_message || 'Processing...'}
            </span>
            <span>{review.progress}%</span>
          </div>
          <Progress value={review.progress} />
        </div>
      )}
      {review.status === 'failed' && (
        <div className="px-5 py-2.5 bg-red-50 dark:bg-red-950/30 border-b text-xs text-red-800 dark:text-red-300 flex items-center justify-between shrink-0">
          <span>
            <strong>Review failed:</strong> {review.error}
          </span>
          <Button size="sm" variant="outline" onClick={() => setRerunOpen(true)}>
            Retry / Switch Mode
          </Button>
        </div>
      )}

      {/* SPLIT-SCREEN WORKSPACE */}
      <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 overflow-hidden">
        {/* LEFT SECTION: Original PDF Drawing Viewer */}
        <div className="lg:col-span-6 xl:col-span-7 p-3 border-r flex flex-col min-h-0 bg-muted/20">
          {review.drawing ? (
            <PdfViewer
              pageCount={review.drawing.page_count}
              pageUrl={(p, dpi) => api.drawingPageUrl(review.drawing!.id, p, dpi)}
              downloadUrl={api.drawingFileUrl(review.drawing.id)}
              fileName={review.drawing.file_name}
              annotations={annotations}
              selectedAnnotationId={selectedFindingId}
              onSelectAnnotation={(fid) => setSelectedFindingId(fid)}
              page={pdfPage}
              onPageChange={setPdfPage}
              className="flex-1 min-h-0"
            />
          ) : (
            <div className="flex-1 flex items-center justify-center text-sm text-muted-foreground border rounded-md">
              Original drawing PDF is unavailable.
            </div>
          )}
        </div>

        {/* RIGHT SECTION: AI Findings, Verification, References & Decision */}
        <div className="lg:col-span-6 xl:col-span-5 flex flex-col min-h-0 overflow-hidden bg-background">
          <Tabs defaultValue="findings" className="flex-1 flex flex-col min-h-0">
            <div className="px-3 pt-2.5 border-b shrink-0">
              <TabsList className="w-full justify-start">
                <TabsTrigger value="findings" className="text-xs">
                  Findings ({review.findings.length})
                </TabsTrigger>
                <TabsTrigger value="references" className="text-xs">
                  References ({review.retrieved_references.length + review.reference_comparison.length})
                </TabsTrigger>
                <TabsTrigger value="extraction" className="text-xs">
                  Extraction
                </TabsTrigger>
                <TabsTrigger value="revisions" className="text-xs">
                  Revisions ({(review.revisions?.length ?? 0) + 1})
                </TabsTrigger>
                <TabsTrigger value="decision" className="text-xs">
                  Decision & Report
                </TabsTrigger>
              </TabsList>
            </div>

            {/* TAB 1: FINDINGS */}
            <TabsContent value="findings" className="flex-1 flex flex-col min-h-0 m-0">
              {/* Filter bar */}
              <div className="px-3 py-2 border-b bg-card flex flex-wrap items-center gap-2 shrink-0">
                <div className="flex items-center gap-1 flex-wrap">
                  {(['ALL', 'FAIL', 'DOUBLE_CHECK', 'PASS', 'NOT_CHECKED'] as const).map((st) => (
                    <Button
                      key={st}
                      size="sm"
                      variant={statusFilter === st ? 'default' : 'outline'}
                      className="h-7 px-2 text-[11px]"
                      onClick={() => setStatusFilter(st)}
                    >
                      {st === 'ALL' ? `All (${review.findings.length})` : st.replace('_', '-')}
                    </Button>
                  ))}
                </div>
                <div className="flex items-center gap-1.5 ml-auto">
                  <Select value={categoryFilter} onValueChange={setCategoryFilter}>
                    <SelectTrigger className="h-7 text-xs w-36">
                      <SelectValue placeholder="Category" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="ALL">All Categories</SelectItem>
                      {categories.map((c) => (
                        <SelectItem key={c} value={c}>
                          {c}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>

                  <Dialog open={addOpen} onOpenChange={setAddOpen}>
                    <DialogTrigger asChild>
                      <Button variant="outline" size="sm" className="h-7 px-2 text-xs">
                        <Plus className="h-3.5 w-3.5 mr-1" />
                        Add
                      </Button>
                    </DialogTrigger>
                    <DialogContent>
                      <DialogHeader>
                        <DialogTitle>Add Manual Engineering Finding</DialogTitle>
                      </DialogHeader>
                      <div className="space-y-3 py-2 text-xs">
                        <div className="grid grid-cols-2 gap-3">
                          <div className="space-y-1">
                            <Label className="text-xs">Category</Label>
                            <Input
                              value={newFinding.category}
                              onChange={(e) => setNewFinding({ ...newFinding, category: e.target.value })}
                            />
                          </div>
                          <div className="space-y-1">
                            <Label className="text-xs">Status</Label>
                            <Select
                              value={newFinding.status}
                              onValueChange={(v) => setNewFinding({ ...newFinding, status: v as ReviewFindingStatus })}
                            >
                              <SelectTrigger>
                                <SelectValue />
                              </SelectTrigger>
                              <SelectContent>
                                <SelectItem value="PASS">PASS</SelectItem>
                                <SelectItem value="FAIL">FAIL</SelectItem>
                                <SelectItem value="DOUBLE_CHECK">DOUBLE-CHECK</SelectItem>
                                <SelectItem value="NOT_CHECKED">NOT CHECKED</SelectItem>
                              </SelectContent>
                            </Select>
                          </div>
                        </div>
                        <div className="space-y-1">
                          <Label className="text-xs">Inspection Item</Label>
                          <Input
                            placeholder="e.g. Chamfer interference with O-ring groove"
                            value={newFinding.inspection_item}
                            onChange={(e) => setNewFinding({ ...newFinding, inspection_item: e.target.value })}
                          />
                        </div>
                        <div className="space-y-1">
                          <Label className="text-xs">Requirement</Label>
                          <Input
                            value={newFinding.requirement}
                            onChange={(e) => setNewFinding({ ...newFinding, requirement: e.target.value })}
                          />
                        </div>
                        <div className="space-y-1">
                          <Label className="text-xs">Drawing Result / Observation</Label>
                          <Textarea
                            rows={2}
                            value={newFinding.drawing_result}
                            onChange={(e) => setNewFinding({ ...newFinding, drawing_result: e.target.value })}
                          />
                        </div>
                        <div className="grid grid-cols-2 gap-3">
                          <div className="space-y-1">
                            <Label className="text-xs">Page</Label>
                            <Input
                              type="number"
                              min={1}
                              value={newFinding.page}
                              onChange={(e) => setNewFinding({ ...newFinding, page: Number(e.target.value) || 1 })}
                            />
                          </div>
                          <div className="space-y-1">
                            <Label className="text-xs">Severity</Label>
                            <Select
                              value={newFinding.severity}
                              onValueChange={(v) => setNewFinding({ ...newFinding, severity: v })}
                            >
                              <SelectTrigger>
                                <SelectValue />
                              </SelectTrigger>
                              <SelectContent>
                                <SelectItem value="Critical">Critical</SelectItem>
                                <SelectItem value="Major">Major</SelectItem>
                                <SelectItem value="Minor">Minor</SelectItem>
                                <SelectItem value="Info">Info</SelectItem>
                              </SelectContent>
                            </Select>
                          </div>
                        </div>
                        <div className="space-y-1">
                          <Label className="text-xs">Reviewer Comment</Label>
                          <Textarea
                            rows={2}
                            value={newFinding.reviewer_comment}
                            onChange={(e) => setNewFinding({ ...newFinding, reviewer_comment: e.target.value })}
                          />
                        </div>
                      </div>
                      <DialogFooter>
                        <Button variant="outline" onClick={() => setAddOpen(false)}>
                          Cancel
                        </Button>
                        <Button onClick={handleAddManualFinding}>Add Finding</Button>
                      </DialogFooter>
                    </DialogContent>
                  </Dialog>
                </div>
              </div>

              {/* Findings List */}
              <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
                {review.ai_summary && (
                  <div className="p-3 rounded-md border bg-card text-xs space-y-1">
                    <div className="font-semibold text-foreground">Analysis Summary</div>
                    <p className="text-muted-foreground leading-relaxed">{review.ai_summary}</p>
                  </div>
                )}

                {filteredFindings.length === 0 ? (
                  <div className="py-10 text-center text-xs text-muted-foreground">
                    No findings match the current filter.
                  </div>
                ) : (
                  filteredFindings.map((f) => (
                    <FindingCard
                      key={f.id}
                      finding={f}
                      selected={selectedFindingId === f.id}
                      onSelect={() => selectFinding(f)}
                      onPatch={(p) => patchFinding(f.id, p)}
                    />
                  ))
                )}
              </div>
            </TabsContent>

            {/* TAB 2: REFERENCES & COMPARISON */}
            <TabsContent value="references" className="flex-1 overflow-y-auto p-3 space-y-4 m-0">
              <div>
                <h3 className="text-sm font-semibold mb-1">Reference Drawing Comparison</h3>
                <p className="text-xs text-muted-foreground mb-2">
                  Previously approved project drawings are for reference only and are not automatically engineering standards.
                </p>
                {review.reference_comparison.length === 0 ? (
                  <div className="text-xs text-muted-foreground border rounded p-3">
                    No previous project reference drawings were selected for comparison.
                  </div>
                ) : (
                  <div className="border rounded-md overflow-hidden">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead className="text-xs">Feature</TableHead>
                          <TableHead className="text-xs">Current</TableHead>
                          <TableHead className="text-xs">Reference</TableHead>
                          <TableHead className="text-xs">Status</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {review.reference_comparison.map((c, idx) => (
                          <TableRow key={idx}>
                            <TableCell className="text-xs font-medium">
                              <div>{c.feature}</div>
                              <div className="text-[10px] text-muted-foreground">{c.reference_drawing}</div>
                            </TableCell>
                            <TableCell className="text-xs font-mono">{c.current_drawing}</TableCell>
                            <TableCell className="text-xs font-mono">{c.reference_value}</TableCell>
                            <TableCell className="text-xs">
                              <Badge variant={c.attention_needed ? 'destructive' : 'secondary'} className="text-[10px]">
                                {c.difference_type}
                              </Badge>
                              <div className="text-[10px] text-muted-foreground mt-0.5">{c.explanation}</div>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </div>

              <div>
                <h3 className="text-sm font-semibold mb-2">Retrieved Engineering Standards & Lessons (RAG)</h3>
                {review.retrieved_references.length === 0 ? (
                  <div className="text-xs text-muted-foreground border rounded p-3">
                    No standard chunks were retrieved for this review.
                  </div>
                ) : (
                  <div className="space-y-2">
                    {review.retrieved_references.map((r, i) => (
                      <Card key={i}>
                        <CardHeader className="py-2.5 px-3">
                          <div className="flex items-center justify-between gap-2">
                            <CardTitle className="text-xs flex items-center gap-1.5">
                              <BookOpen className="h-3.5 w-3.5 text-primary" />
                              {r.doc_number ? `${r.doc_number} — ` : ''}
                              {r.title}
                            </CardTitle>
                            <Badge variant="outline" className="text-[10px]">
                              Rev {r.revision || '—'} {r.page ? `• p.${r.page}` : ''}
                            </Badge>
                          </div>
                          <CardDescription className="text-[11px]">
                            {r.heading || r.library} • {r.inclusion} • score {r.score}
                          </CardDescription>
                        </CardHeader>
                        <CardContent className="px-3 pb-2.5 text-xs text-muted-foreground whitespace-pre-wrap">
                          {r.text}
                        </CardContent>
                      </Card>
                    ))}
                  </div>
                )}
              </div>
            </TabsContent>

            {/* TAB 3: EXTRACTION DATA */}
            <TabsContent value="extraction" className="flex-1 overflow-y-auto p-3 space-y-3 m-0 text-xs">
              {review.extraction_summary?.warnings && review.extraction_summary.warnings.length > 0 && (
                <Alert>
                  <AlertTriangle className="h-4 w-4" />
                  <AlertTitle className="text-xs">Extraction Warnings</AlertTitle>
                  <AlertDescription className="text-xs space-y-1">
                    {review.extraction_summary.warnings.map((w, i) => (
                      <div key={i}>• {w}</div>
                    ))}
                  </AlertDescription>
                </Alert>
              )}

              <Card>
                <CardHeader className="py-2.5 px-3">
                  <CardTitle className="text-xs">Detected Drawing Specifications</CardTitle>
                </CardHeader>
                <CardContent className="px-3 pb-3 grid grid-cols-2 gap-2">
                  <div>
                    <span className="text-muted-foreground">Units:</span>{' '}
                    <strong>{review.extraction_summary?.units?.value || 'Not detected'}</strong>
                  </div>
                  <div>
                    <span className="text-muted-foreground">General Tolerance:</span>{' '}
                    <strong>{review.extraction_summary?.general_tolerance?.value || 'Not detected'}</strong>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Projection:</span>{' '}
                    <strong>{review.extraction_summary?.projection || 'Not detected'}</strong>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Total Features:</span>{' '}
                    <strong>{review.extraction_summary?.feature_total ?? 0}</strong>
                  </div>
                  <div className="col-span-2">
                    <span className="text-muted-foreground">Materials:</span>{' '}
                    <strong>{review.extraction_summary?.materials?.join(', ') || 'None detected'}</strong>
                  </div>
                  <div className="col-span-2">
                    <span className="text-muted-foreground">Surface Treatments:</span>{' '}
                    <strong>{review.extraction_summary?.surface_treatments?.join(', ') || 'None detected'}</strong>
                  </div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="py-2.5 px-3">
                  <CardTitle className="text-xs">Extracted Title Block Fields</CardTitle>
                </CardHeader>
                <CardContent className="px-3 pb-3 space-y-1">
                  {Object.entries(review.extraction_summary?.title_block || {}).length === 0 ? (
                    <span className="text-muted-foreground">No title block fields extracted.</span>
                  ) : (
                    Object.entries(review.extraction_summary?.title_block || {}).map(([k, v]) => (
                      <div key={k} className="flex justify-between border-b py-1 last:border-0">
                        <span className="text-muted-foreground capitalize">{k.replace('_', ' ')}</span>
                        <span className="font-mono font-medium">
                          {v.value} <span className="text-muted-foreground">({Math.round(v.confidence * 100)}%)</span>
                        </span>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="py-2.5 px-3">
                  <CardTitle className="text-xs">Extracted Feature Counts</CardTitle>
                </CardHeader>
                <CardContent className="px-3 pb-3 flex flex-wrap gap-1.5">
                  {Object.entries(review.extraction_summary?.feature_counts || {}).map(([k, v]) => (
                    <Badge key={k} variant="secondary" className="text-[11px]">
                      {k}: {v}
                    </Badge>
                  ))}
                </CardContent>
              </Card>
            </TabsContent>

            {/* TAB 4: REVISIONS */}
            <TabsContent value="revisions" className="flex-1 overflow-y-auto p-3 space-y-3 m-0 text-xs">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold">Linked Revision History</h3>
                  <p className="text-xs text-muted-foreground">
                    Latest and previous revisions linked inside this single review container.
                  </p>
                </div>
                <Button size="sm" variant="outline" onClick={() => setRevOpen(true)} disabled={review.status === 'processing'}>
                  <Upload className="h-3.5 w-3.5 mr-1.5" />
                  Upload New Revision
                </Button>
              </div>

              {/* Current active revision */}
              <Card className="border-primary/50">
                <CardHeader className="py-2.5 px-3">
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle className="text-xs flex items-center gap-1.5">
                      <Badge className="text-[10px]">Current</Badge>
                      Container Rev #{review.revision_seq ?? 1}
                      {review.drawing_revision ? ` • Drawing Rev ${review.drawing_revision}` : ''}
                    </CardTitle>
                    {review.status === 'completed' && (
                      <a href={api.reportDownloadUrl(review.id)} target="_blank" rel="noreferrer">
                        <Button size="sm" variant="outline" className="h-6 px-2 text-[11px]">
                          <Download className="h-3 w-3 mr-1" />
                          PDF
                        </Button>
                      </a>
                    )}
                  </div>
                  <CardDescription className="text-[11px]">
                    {review.drawing?.file_name || review.file_name} • {review.review_date} • {review.final_decision || 'Pending decision'}
                  </CardDescription>
                </CardHeader>
                <CardContent className="px-3 pb-2.5 flex gap-2 tabular-nums">
                  <span className="text-emerald-700 font-medium">{review.counts.pass} PASS</span>
                  <span className="text-red-700 font-medium">{review.counts.fail} FAIL</span>
                  <span className="text-amber-700 font-medium">{review.counts.double_check} DOUBLE-CHECK</span>
                </CardContent>
              </Card>

              {/* Archived previous revisions */}
              {(review.revisions ?? [])
                .slice()
                .reverse()
                .map((rv) => (
                  <Card key={rv.id}>
                    <CardHeader className="py-2.5 px-3">
                      <div className="flex items-center justify-between gap-2">
                        <CardTitle className="text-xs">
                          Container Rev #{rv.revision_seq}
                          {rv.drawing_revision ? ` • Drawing Rev ${rv.drawing_revision}` : ''}
                        </CardTitle>
                        {rv.has_report && (
                          <a href={api.revisionReportUrl(review.id, rv.id)} target="_blank" rel="noreferrer">
                            <Button size="sm" variant="outline" className="h-6 px-2 text-[11px]">
                              <Download className="h-3 w-3 mr-1" />
                              Archived PDF
                            </Button>
                          </a>
                        )}
                      </div>
                      <CardDescription className="text-[11px]">
                        {rv.file_name} • {rv.review_date} • {rv.final_decision || 'No decision recorded'}
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="px-3 pb-2.5 space-y-1">
                      <div className="flex gap-2 tabular-nums">
                        <span className="text-emerald-700 font-medium">{rv.counts?.pass ?? 0} PASS</span>
                        <span className="text-red-700 font-medium">{rv.counts?.fail ?? 0} FAIL</span>
                        <span className="text-amber-700 font-medium">{rv.counts?.double_check ?? 0} DOUBLE-CHECK</span>
                      </div>
                      {rv.reviewer_comments && (
                        <div className="text-[11px] text-muted-foreground">Comments: {rv.reviewer_comments}</div>
                      )}
                    </CardContent>
                  </Card>
                ))}
            </TabsContent>

            {/* TAB 5: DECISION & REPORT */}
            <TabsContent value="decision" className="flex-1 overflow-y-auto p-3 space-y-4 m-0">
              <Alert variant={(review.unverified_count ?? 0) > 0 ? 'destructive' : 'default'}>
                <FileCheck2 className="h-4 w-4" />
                <AlertTitle className="text-xs font-semibold">
                  {(review.unverified_count ?? 0) > 0
                    ? `Verification Reminder: ${review.unverified_count} FAIL / DOUBLE-CHECK item(s) still pending review`
                    : 'All FAIL / DOUBLE-CHECK findings verified — Ready for Visual PDF Export'}
                </AlertTitle>
                <AlertDescription className="text-xs">
                  Confirm, correct, or comment on any double-check / failed findings before generating the final report.
                  The exported PDF automatically embeds <strong>annotated drawing pictures</strong> (highlighted bounding boxes)
                  so it remains a complete visual record even if you later delete this review container.
                </AlertDescription>
              </Alert>

              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label className="text-xs">Final Engineering Decision</Label>
                  <Select value={finalDecision} onValueChange={setFinalDecision}>
                    <SelectTrigger>
                      <SelectValue placeholder="Select final decision..." />
                    </SelectTrigger>
                    <SelectContent>
                      {DECISIONS.map((d) => (
                        <SelectItem key={d} value={d}>
                          {d}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>

                <div className="space-y-1.5">
                  <Label className="text-xs">Reviewer Comments (for internal engineering & supplier feedback)</Label>
                  <Textarea
                    rows={4}
                    placeholder="Summarize supplier action items, dimension corrections, or deviations..."
                    value={reviewerComments}
                    onChange={(e) => setReviewerComments(e.target.value)}
                  />
                </div>

                <div className="space-y-1.5">
                  <Label className="text-xs">Final Assessment</Label>
                  <Textarea
                    rows={3}
                    placeholder="Overall engineering judgement and conditions for release..."
                    value={finalAssessment}
                    onChange={(e) => setFinalAssessment(e.target.value)}
                  />
                </div>

                <div className="flex flex-wrap gap-2 pt-1">
                  <Button variant="outline" size="sm" onClick={saveFinalReview} disabled={savingDecision}>
                    {savingDecision ? <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5 mr-1.5" />}
                    Save Decision & Comments
                  </Button>
                  <Button size="sm" onClick={handleGenerateReport} disabled={generatingReport}>
                    {generatingReport ? <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" /> : <FileDown className="h-3.5 w-3.5 mr-1.5" />}
                    Generate & Download PDF Report
                  </Button>
                </div>
              </div>

              {review.benchmark?.has_benchmark && (
                <Card>
                  <CardHeader className="py-2.5 px-3">
                    <CardTitle className="text-xs">
                      Benchmark Evaluation: {review.benchmark.matched} / {review.benchmark.total_expected} known issues detected (
                      {Math.round((review.benchmark.recall ?? 0) * 100)}% recall)
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="px-3 pb-3 space-y-1.5 text-xs">
                    {review.benchmark.details.map((d) => (
                      <div key={d.index} className="flex items-center justify-between border-b py-1 last:border-0">
                        <span>{d.description}</span>
                        <Badge variant={d.detected ? 'default' : 'destructive'} className="text-[10px]">
                          {d.detected ? `Detected (${d.matched_finding_status})` : 'Missed'}
                        </Badge>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              )}
            </TabsContent>
          </Tabs>
        </div>
      </div>
    </div>
  )
}

function FindingCard({
  finding: f,
  selected,
  onSelect,
  onPatch,
}: {
  finding: FindingItem
  selected: boolean
  onSelect: () => void
  onPatch: (patch: Record<string, unknown>) => Promise<void>
}) {
  const [expanded, setExpanded] = useState(selected || f.status === 'FAIL')
  const [comment, setComment] = useState(f.reviewer_comment || '')
  const [corrected, setCorrected] = useState(f.corrected_value || '')

  useEffect(() => {
    if (selected) setExpanded(true)
  }, [selected])

  return (
    <div
      onClick={onSelect}
      className={cn(
        'rounded-md border bg-card p-3 transition-all cursor-pointer space-y-2',
        selected ? 'border-primary ring-1 ring-primary' : 'hover:border-slate-300 dark:hover:border-slate-700',
        f.resolved && 'opacity-75',
      )}
    >
      {/* Top Row */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-[11px] font-mono text-muted-foreground">#{f.seq}</span>
            <span className="text-xs font-semibold leading-snug">{f.inspection_item}</span>
          </div>
          <div className="flex items-center gap-1.5 mt-1 flex-wrap text-[11px] text-muted-foreground">
            <span>{f.category}</span>
            <span>•</span>
            <span className="uppercase">{f.source}</span>
            {f.page && (
              <>
                <span>•</span>
                <span className="text-primary font-medium">Page {f.page}</span>
              </>
            )}
            <SeverityBadge severity={f.severity} />
            {f.resolved && (
              <Badge variant="outline" className="text-[10px] py-0 border-emerald-400 text-emerald-700">
                Resolved
              </Badge>
            )}
            {f.reviewer_decision !== 'pending' && (
              <Badge variant="secondary" className="text-[10px] py-0 capitalize">
                {f.reviewer_decision}
              </Badge>
            )}
          </div>
        </div>
        <StatusBadge status={f.status} compact />
      </div>

      {/* Compact Result Preview */}
      <div className="text-xs space-y-1">
        {f.requirement && (
          <div>
            <span className="text-muted-foreground">Requirement: </span>
            <span>{f.requirement}</span>
          </div>
        )}
        <div>
          <span className="text-muted-foreground">Drawing result: </span>
          <span className="font-medium">{f.drawing_result || '—'}</span>
          {f.corrected_value && (
            <span className="ml-1.5 text-teal-700 dark:text-teal-300 font-medium">
              (Corrected: {f.corrected_value})
            </span>
          )}
        </div>
      </div>

      {/* Expandable Details & Human Verification Controls */}
      <div className="flex items-center justify-between pt-1">
        <button
          type="button"
          className="text-[11px] text-primary hover:underline"
          onClick={(e) => {
            e.stopPropagation()
            setExpanded((v) => !v)
          }}
        >
          {expanded ? 'Hide verification controls' : 'Inspect & verify'}
        </button>

        {/* Quick Accept / Reject / Resolve */}
        <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
          <Button
            size="sm"
            variant={f.reviewer_decision === 'accepted' ? 'default' : 'outline'}
            className="h-6 px-2 text-[11px]"
            onClick={() => onPatch({ reviewer_decision: 'accepted' })}
            title="Accept finding"
          >
            <Check className="h-3 w-3 mr-1" />
            Accept
          </Button>
          <Button
            size="sm"
            variant={f.reviewer_decision === 'rejected' ? 'destructive' : 'outline'}
            className="h-6 px-2 text-[11px]"
            onClick={() => onPatch({ reviewer_decision: 'rejected' })}
            title="Reject AI finding"
          >
            <X className="h-3 w-3 mr-1" />
            Reject
          </Button>
        </div>
      </div>

      {expanded && (
        <div className="pt-2 border-t space-y-2.5 text-xs" onClick={(e) => e.stopPropagation()}>
          {f.explanation && (
            <div>
              <div className="text-[11px] font-medium text-muted-foreground">Explanation</div>
              <p className="mt-0.5 leading-relaxed">{f.explanation}</p>
            </div>
          )}
          {f.recommendation && (
            <div>
              <div className="text-[11px] font-medium text-muted-foreground">Recommendation</div>
              <p className="mt-0.5 text-primary">{f.recommendation}</p>
            </div>
          )}
          <div className="grid grid-cols-2 gap-2 bg-muted/40 rounded p-2 text-[11px]">
            <div>
              <span className="text-muted-foreground">Evidence type: </span>
              <span className="capitalize font-medium">{f.evidence_type || 'none'}</span>
            </div>
            <div>
              <span className="text-muted-foreground">Reference: </span>
              <span className="font-medium">{f.reference_text || '—'}</span>
            </div>
            <div>
              <span className="text-muted-foreground">Extraction conf.: </span>
              <span className="font-mono">
                {f.extraction_confidence != null ? `${Math.round(f.extraction_confidence * 100)}%` : '—'}
              </span>
            </div>
            <div>
              <span className="text-muted-foreground">Compliance conf.: </span>
              <span className="font-mono">
                {f.compliance_confidence != null ? `${Math.round(f.compliance_confidence * 100)}%` : '—'}
              </span>
            </div>
          </div>

          {/* Human Override & Comment Form */}
          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1">
              <Label className="text-[11px]">Review Status</Label>
              <Select value={f.status} onValueChange={(v) => onPatch({ status: v })}>
                <SelectTrigger className="h-7 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="PASS">PASS</SelectItem>
                  <SelectItem value="FAIL">FAIL</SelectItem>
                  <SelectItem value="DOUBLE_CHECK">DOUBLE-CHECK</SelectItem>
                  <SelectItem value="NOT_CHECKED">NOT CHECKED</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label className="text-[11px]">Correct Extracted Value</Label>
              <Input
                className="h-7 text-xs"
                placeholder="Enter verified value..."
                value={corrected}
                onChange={(e) => setCorrected(e.target.value)}
              />
            </div>
          </div>

          <div className="space-y-1">
            <Label className="text-[11px]">Reviewer Comment</Label>
            <Textarea
              rows={2}
              className="text-xs"
              placeholder="Add engineering verification note..."
              value={comment}
              onChange={(e) => setComment(e.target.value)}
            />
          </div>

          <div className="flex items-center justify-between gap-2">
            <Button
              size="sm"
              variant="outline"
              className="h-7 text-xs"
              onClick={() => onPatch({ resolved: !f.resolved })}
            >
              {f.resolved ? 'Reopen Issue' : 'Mark Resolved'}
            </Button>
            <Button
              size="sm"
              className="h-7 text-xs"
              onClick={() =>
                onPatch({ reviewer_comment: comment, corrected_value: corrected }).then(() =>
                  toast.success('Finding updated.'),
                )
              }
            >
              Save Verification
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
