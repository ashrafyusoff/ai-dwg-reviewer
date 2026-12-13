import { useEffect, useState } from 'react'
import { BookOpen, Eye, Lightbulb, Plus, RefreshCw, Search, Trash2, Upload } from 'lucide-react'
import { toast } from 'sonner'
import { PdfViewer } from '@/components/PdfViewer'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { api, formatBytes } from '@/lib/api'
import type { LessonItem, LibraryDocument, ReviewDetail } from '@/types/api'

export function StandardsLibraryPage() {
  const [docs, setDocs] = useState<LibraryDocument[]>([])
  const [lessons, setLessons] = useState<LessonItem[]>([])
  const [q, setQ] = useState('')
  const [loading, setLoading] = useState(true)

  // Upload standard modal
  const [uploadOpen, setUploadOpen] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [meta, setMeta] = useState({
    title: '',
    doc_type: 'design_standard',
    doc_number: '',
    revision: '',
    category: 'Dimensional & Tolerance',
    product: '',
    platform: '',
    part_category: '',
    effective_date: '',
    notes: '',
  })

  // Document viewer modal
  const [viewing, setViewing] = useState<LibraryDocument | null>(null)

  // RAG Search preview
  const [ragQuery, setRagQuery] = useState('')
  const [ragPart, setRagPart] = useState('')
  const [ragResults, setRagResults] = useState<ReviewDetail['retrieved_references']>([])
  const [searchingRag, setSearchingRag] = useState(false)

  // Lessons modal
  const [lessonOpen, setLessonOpen] = useState(false)
  const [lessonForm, setLessonForm] = useState({
    title: '',
    product: '',
    platform: '',
    part_category: '',
    supplier: '',
    drawing_number: '',
    original_issue: '',
    problem_description: '',
    root_cause: '',
    supplier_correction: '',
    final_decision: '',
    lessons_learned: '',
    source_review_id: null as number | null,
  })

  const load = () => {
    setLoading(true)
    Promise.all([api.listDocuments({ library: 'standard', q }), api.listLessons(q)])
      .then(([d, l]) => {
        setDocs(d)
        setLessons(l)
      })
      .catch((e) => toast.error(e.message))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [])

  const handleUpload = async () => {
    if (!file) {
      toast.error('Select a PDF standard document.')
      return
    }
    setUploading(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('library', 'standard')
      fd.append('title', meta.title || file.name.replace(/\.pdf$/i, ''))
      Object.entries(meta).forEach(([k, v]) => {
        if (k !== 'title') fd.append(k, v)
      })
      await api.uploadDocument(fd)
      toast.success('Engineering standard uploaded and indexed locally.')
      setUploadOpen(false)
      setFile(null)
      setMeta({
        title: '',
        doc_type: 'design_standard',
        doc_number: '',
        revision: '',
        category: 'Dimensional & Tolerance',
        product: '',
        platform: '',
        part_category: '',
        effective_date: '',
        notes: '',
      })
      load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  const openViewer = async (id: number) => {
    try {
      const full = await api.getDocument(id)
      setViewing(full)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to load document')
    }
  }

  const runRagSearch = async () => {
    if (!ragQuery.trim()) return
    setSearchingRag(true)
    try {
      const res = await api.searchKnowledge({
        query: ragQuery,
        library: 'standard',
        part_category: ragPart,
        top_k: 8,
      })
      setRagResults(res.chunks)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Search failed')
    } finally {
      setSearchingRag(false)
    }
  }

  const saveLesson = async () => {
    if (!lessonForm.title.trim()) {
      toast.error('Lesson title is required.')
      return
    }
    try {
      await api.createLesson(lessonForm)
      toast.success('Engineering lesson learned recorded.')
      setLessonOpen(false)
      setLessonForm({
        title: '',
        product: '',
        platform: '',
        part_category: '',
        supplier: '',
        drawing_number: '',
        original_issue: '',
        problem_description: '',
        root_cause: '',
        supplier_correction: '',
        final_decision: '',
        lessons_learned: '',
        source_review_id: null,
      })
      load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to save lesson')
    }
  }

  return (
    <div className="p-6 space-y-5 max-w-[1440px] w-full mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Engineering Standards Library</h1>
          <p className="text-sm text-muted-foreground">
            Manage internal mechanical design standards, guidelines, RAG search indexing, and lessons learned.
          </p>
        </div>
        <div className="flex gap-2">
          <Dialog open={uploadOpen} onOpenChange={setUploadOpen}>
            <DialogTrigger asChild>
              <Button size="sm">
                <Upload className="h-4 w-4 mr-1.5" />
                Import Standard PDF
              </Button>
            </DialogTrigger>
            <DialogContent className="max-w-xl">
              <DialogHeader>
                <DialogTitle>Import Engineering Standard / Design Guideline</DialogTitle>
              </DialogHeader>
              <div className="space-y-3 py-2 text-xs">
                <div className="space-y-1">
                  <Label className="text-xs">PDF Document</Label>
                  <Input type="file" accept=".pdf,application/pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1 col-span-2">
                    <Label className="text-xs">Document Title</Label>
                    <Input
                      placeholder="e.g. Mounting Plate Design Standard"
                      value={meta.title}
                      onChange={(e) => setMeta({ ...meta, title: e.target.value })}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Document Number</Label>
                    <Input
                      placeholder="e.g. SEMI-MECH-MP-010"
                      value={meta.doc_number}
                      onChange={(e) => setMeta({ ...meta, doc_number: e.target.value })}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Revision</Label>
                    <Input
                      placeholder="e.g. Rev B"
                      value={meta.revision}
                      onChange={(e) => setMeta({ ...meta, revision: e.target.value })}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Category</Label>
                    <Select value={meta.category} onValueChange={(v) => setMeta({ ...meta, category: v })}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {[
                          'Dimensional & Tolerance',
                          'Internal Mechanical Design Standard',
                          'Company Mechanical Guideline',
                          'Machine-Specific Requirement',
                          'Material Requirement',
                          'Surface Finishing',
                          'Manufacturing Requirement',
                          'Assembly Requirement',
                        ].map((c) => (
                          <SelectItem key={c} value={c}>
                            {c}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Applicable Part Category</Label>
                    <Input
                      placeholder="e.g. Mounting Plate"
                      value={meta.part_category}
                      onChange={(e) => setMeta({ ...meta, part_category: e.target.value })}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Applicable Platform</Label>
                    <Input
                      placeholder="e.g. 300mm Vacuum Platform"
                      value={meta.platform}
                      onChange={(e) => setMeta({ ...meta, platform: e.target.value })}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Applicable Product</Label>
                    <Input
                      placeholder="e.g. Wafer Prober WP-300"
                      value={meta.product}
                      onChange={(e) => setMeta({ ...meta, product: e.target.value })}
                    />
                  </div>
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Notes</Label>
                  <Textarea rows={2} value={meta.notes} onChange={(e) => setMeta({ ...meta, notes: e.target.value })} />
                </div>
              </div>
              <DialogFooter>
                <Button variant="outline" onClick={() => setUploadOpen(false)}>
                  Cancel
                </Button>
                <Button onClick={handleUpload} disabled={uploading}>
                  {uploading ? 'Indexing...' : 'Import & Index'}
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        </div>
      </div>

      <Tabs defaultValue="standards">
        <TabsList>
          <TabsTrigger value="standards">Standards & Guidelines ({docs.length})</TabsTrigger>
          <TabsTrigger value="rag">Hybrid RAG Retrieval Tester</TabsTrigger>
          <TabsTrigger value="lessons">Lessons Learned ({lessons.length})</TabsTrigger>
        </TabsList>

        {/* STANDARDS TABLE */}
        <TabsContent value="standards" className="mt-4">
          <Card>
            <CardHeader className="pb-3">
              <div className="flex gap-2">
                <div className="relative flex-1">
                  <Search className="h-4 w-4 absolute left-2.5 top-2.5 text-muted-foreground" />
                  <Input
                    className="pl-8"
                    placeholder="Filter standards by number, title, platform, or part category..."
                    value={q}
                    onChange={(e) => setQ(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && load()}
                  />
                </div>
                <Button variant="outline" onClick={load}>
                  Search
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {loading ? (
                <div className="py-8 text-center text-sm text-muted-foreground">Loading standards...</div>
              ) : docs.length === 0 ? (
                <div className="py-10 text-center text-sm text-muted-foreground">
                  No engineering standards uploaded yet. Import a PDF standard or load the fictional sample dataset from Dashboard / Settings.
                </div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Standard</TableHead>
                      <TableHead>Revision</TableHead>
                      <TableHead>Applicability</TableHead>
                      <TableHead>Index Status</TableHead>
                      <TableHead className="text-right">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {docs.map((d) => (
                      <TableRow key={d.id}>
                        <TableCell>
                          <div className="font-medium text-sm flex items-center gap-1.5">
                            <BookOpen className="h-3.5 w-3.5 text-primary shrink-0" />
                            <span>{d.doc_number ? `${d.doc_number} — ${d.title}` : d.title}</span>
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            {d.file_name} • {formatBytes(d.file_size)} • {d.page_count} page(s)
                          </div>
                        </TableCell>
                        <TableCell className="text-xs font-mono">{d.revision || '—'}</TableCell>
                        <TableCell className="text-xs">
                          <div>{d.category || '—'}</div>
                          <div className="text-[11px] text-muted-foreground">
                            {[d.part_category, d.platform, d.product].filter(Boolean).join(' • ') || 'All parts'}
                          </div>
                        </TableCell>
                        <TableCell className="text-xs">
                          <Badge variant={d.index_status === 'indexed' ? 'default' : 'destructive'} className="text-[10px]">
                            {d.index_status} ({d.chunk_count} chunks)
                          </Badge>
                        </TableCell>
                        <TableCell className="text-right">
                          <div className="flex items-center justify-end gap-1">
                            <Button variant="outline" size="sm" className="h-7 px-2 text-xs" onClick={() => openViewer(d.id)}>
                              <Eye className="h-3.5 w-3.5 mr-1" />
                              Inspect
                            </Button>
                            <Button
                              variant="outline"
                              size="icon"
                              className="h-7 w-7"
                              title="Re-index PDF"
                              onClick={() =>
                                api.reindexDocument(d.id).then(() => {
                                  toast.success('Document re-indexed.')
                                  load()
                                })
                              }
                            >
                              <RefreshCw className="h-3.5 w-3.5" />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              className="h-7 w-7 text-muted-foreground hover:text-destructive"
                              onClick={() => {
                                if (!window.confirm(`Delete '${d.title}'?`)) return
                                api.deleteDocument(d.id).then(() => {
                                  toast.success('Standard deleted.')
                                  load()
                                })
                              }}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* HYBRID RAG SEARCH TESTER */}
        <TabsContent value="rag" className="mt-4">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Hybrid Local RAG Retrieval Preview</CardTitle>
              <CardDescription>
                Test BM25 keyword + TF-IDF/LSA semantic retrieval over your locally indexed engineering standards.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-wrap gap-2">
                <Input
                  className="flex-1 min-w-[240px]"
                  placeholder="e.g. mounting plate hole diameter tolerance anodized roughness"
                  value={ragQuery}
                  onChange={(e) => setRagQuery(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && runRagSearch()}
                />
                <Input
                  className="w-52"
                  placeholder="Part category filter (optional)"
                  value={ragPart}
                  onChange={(e) => setRagPart(e.target.value)}
                />
                <Button onClick={runRagSearch} disabled={searchingRag}>
                  <Search className="h-4 w-4 mr-1.5" />
                  {searchingRag ? 'Searching...' : 'Retrieve'}
                </Button>
              </div>
              {ragResults.length > 0 && (
                <div className="space-y-2">
                  {ragResults.map((r, i) => (
                    <div key={i} className="border rounded-md p-3 bg-card text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold">
                          {r.doc_number} — {r.title} (Rev {r.revision || '—'}, p.{r.page})
                        </span>
                        <Badge variant="secondary" className="text-[10px]">
                          score {r.score} (kw {r.keyword_score} / sem {r.semantic_score})
                        </Badge>
                      </div>
                      {r.heading && <div className="text-primary font-medium">{r.heading}</div>}
                      <p className="text-muted-foreground whitespace-pre-wrap">{r.text}</p>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* LESSONS LEARNED */}
        <TabsContent value="lessons" className="mt-4 space-y-4">
          <div className="flex justify-end">
            <Dialog open={lessonOpen} onOpenChange={setLessonOpen}>
              <DialogTrigger asChild>
                <Button size="sm">
                  <Plus className="h-4 w-4 mr-1.5" />
                  Record Lesson Learned
                </Button>
              </DialogTrigger>
              <DialogContent className="max-w-xl max-h-[88vh] overflow-y-auto">
                <DialogHeader>
                  <DialogTitle>Record Previous Engineering Review Finding / Lesson Learned</DialogTitle>
                </DialogHeader>
                <div className="space-y-3 py-2 text-xs">
                  <div className="space-y-1">
                    <Label className="text-xs">Title</Label>
                    <Input
                      placeholder="Short summary of the design issue"
                      value={lessonForm.title}
                      onChange={(e) => setLessonForm({ ...lessonForm, title: e.target.value })}
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <Input
                      placeholder="Part Category"
                      value={lessonForm.part_category}
                      onChange={(e) => setLessonForm({ ...lessonForm, part_category: e.target.value })}
                    />
                    <Input
                      placeholder="Machine Platform"
                      value={lessonForm.platform}
                      onChange={(e) => setLessonForm({ ...lessonForm, platform: e.target.value })}
                    />
                    <Input
                      placeholder="Supplier"
                      value={lessonForm.supplier}
                      onChange={(e) => setLessonForm({ ...lessonForm, supplier: e.target.value })}
                    />
                    <Input
                      placeholder="Drawing Number"
                      value={lessonForm.drawing_number}
                      onChange={(e) => setLessonForm({ ...lessonForm, drawing_number: e.target.value })}
                    />
                  </div>
                  <Textarea
                    rows={2}
                    placeholder="Original issue"
                    value={lessonForm.original_issue}
                    onChange={(e) => setLessonForm({ ...lessonForm, original_issue: e.target.value })}
                  />
                  <Textarea
                    rows={2}
                    placeholder="Problem description"
                    value={lessonForm.problem_description}
                    onChange={(e) => setLessonForm({ ...lessonForm, problem_description: e.target.value })}
                  />
                  <Textarea
                    rows={2}
                    placeholder="Root cause (if known)"
                    value={lessonForm.root_cause}
                    onChange={(e) => setLessonForm({ ...lessonForm, root_cause: e.target.value })}
                  />
                  <Textarea
                    rows={2}
                    placeholder="Supplier correction"
                    value={lessonForm.supplier_correction}
                    onChange={(e) => setLessonForm({ ...lessonForm, supplier_correction: e.target.value })}
                  />
                  <Input
                    placeholder="Final engineering decision"
                    value={lessonForm.final_decision}
                    onChange={(e) => setLessonForm({ ...lessonForm, final_decision: e.target.value })}
                  />
                  <Textarea
                    rows={2}
                    placeholder="Lessons learned (retrieved by AI on future reviews)"
                    value={lessonForm.lessons_learned}
                    onChange={(e) => setLessonForm({ ...lessonForm, lessons_learned: e.target.value })}
                  />
                </div>
                <DialogFooter>
                  <Button variant="outline" onClick={() => setLessonOpen(false)}>
                    Cancel
                  </Button>
                  <Button onClick={saveLesson}>Save Lesson</Button>
                </DialogFooter>
              </DialogContent>
            </Dialog>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {lessons.length === 0 ? (
              <Card className="md:col-span-2">
                <CardContent className="py-10 text-center text-sm text-muted-foreground">
                  No engineering lessons learned recorded yet.
                </CardContent>
              </Card>
            ) : (
              lessons.map((l) => (
                <Card key={l.id}>
                  <CardHeader className="pb-2">
                    <div className="flex items-start justify-between gap-2">
                      <CardTitle className="text-sm flex items-center gap-1.5">
                        <Lightbulb className="h-4 w-4 text-amber-500 shrink-0" />
                        {l.title}
                      </CardTitle>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7 text-muted-foreground hover:text-destructive"
                        onClick={() => api.deleteLesson(l.id).then(load)}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                    <CardDescription className="text-xs">
                      {[l.part_category, l.platform, l.supplier, l.drawing_number].filter(Boolean).join(' • ')}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="text-xs space-y-1.5">
                    {l.original_issue && (
                      <div>
                        <strong>Issue:</strong> {l.original_issue}
                      </div>
                    )}
                    {l.root_cause && (
                      <div>
                        <strong>Root cause:</strong> {l.root_cause}
                      </div>
                    )}
                    {l.supplier_correction && (
                      <div>
                        <strong>Correction:</strong> {l.supplier_correction}
                      </div>
                    )}
                    {l.lessons_learned && (
                      <div className="p-2 rounded bg-secondary/70">
                        <strong>Lesson:</strong> {l.lessons_learned}
                      </div>
                    )}
                  </CardContent>
                </Card>
              ))
            )}
          </div>
        </TabsContent>
      </Tabs>

      {/* Document Inspector Dialog */}
      <Dialog open={Boolean(viewing)} onOpenChange={(o) => !o && setViewing(null)}>
        <DialogContent className="max-w-5xl max-h-[90vh] overflow-y-auto">
          {viewing && (
            <>
              <DialogHeader>
                <DialogTitle>
                  {viewing.doc_number ? `${viewing.doc_number} — ` : ''}
                  {viewing.title} (Rev {viewing.revision || '—'})
                </DialogTitle>
              </DialogHeader>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <PdfViewer
                  pageCount={viewing.page_count}
                  pageUrl={(p, dpi) => api.documentPageUrl(viewing.id, p, dpi)}
                  downloadUrl={api.documentFileUrl(viewing.id)}
                  fileName={viewing.file_name}
                  className="h-[500px]"
                />
                <div className="space-y-2 max-h-[500px] overflow-y-auto pr-1 text-xs">
                  <div className="font-semibold">Indexed RAG Chunks ({viewing.chunks?.length ?? 0})</div>
                  {(viewing.chunks ?? []).map((c) => (
                    <div key={c.id} className="border rounded p-2.5 space-y-1">
                      <div className="font-medium text-primary">
                        Page {c.page} {c.heading ? `• ${c.heading}` : ''}
                      </div>
                      <p className="text-muted-foreground whitespace-pre-wrap">{c.text}</p>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
