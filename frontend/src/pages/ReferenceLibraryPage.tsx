import { useEffect, useState } from 'react'
import { Eye, FolderKanban, RefreshCw, Search, Trash2, Upload } from 'lucide-react'
import { toast } from 'sonner'
import { PdfViewer } from '@/components/PdfViewer'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import { api, formatBytes } from '@/lib/api'
import type { LibraryDocument } from '@/types/api'

const APPROVAL_STATUSES = ['Approved', 'Rejected', 'Approved with changes', 'For reference only']

export function ReferenceLibraryPage() {
  const [docs, setDocs] = useState<LibraryDocument[]>([])
  const [q, setQ] = useState('')
  const [approvalFilter, setApprovalFilter] = useState('all')
  const [loading, setLoading] = useState(true)

  const [uploadOpen, setUploadOpen] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [meta, setMeta] = useState({
    title: '',
    project: '',
    product: '',
    platform: '',
    part_category: '',
    supplier: '',
    drawing_number: '',
    revision: '',
    approval_status: 'Approved',
    approval_date: '',
    notes: '',
  })

  const [viewing, setViewing] = useState<LibraryDocument | null>(null)

  const load = () => {
    setLoading(true)
    const params: Record<string, string> = { library: 'reference' }
    if (q.trim()) params.q = q.trim()
    if (approvalFilter !== 'all') params.approval_status = approvalFilter
    api
      .listDocuments(params)
      .then(setDocs)
      .catch((e) => toast.error(e.message))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [approvalFilter])

  const handleUpload = async () => {
    if (!file) {
      toast.error('Select a supplier reference drawing PDF.')
      return
    }
    setUploading(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('library', 'reference')
      fd.append('doc_type', 'supplier_drawing')
      fd.append('title', meta.title || meta.drawing_number || file.name.replace(/\.pdf$/i, ''))
      fd.append('doc_number', meta.drawing_number)
      Object.entries(meta).forEach(([k, v]) => {
        if (k !== 'title') fd.append(k, v)
      })
      await api.uploadDocument(fd)
      toast.success('Reference drawing imported and features extracted.')
      setUploadOpen(false)
      setFile(null)
      load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="p-6 space-y-5 max-w-[1440px] w-full mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Reference Drawing Library</h1>
          <p className="text-sm text-muted-foreground">
            Historical supplier drawings for cross-project comparison. Remember: previously approved drawings are references only, not engineering standards.
          </p>
        </div>

        <Dialog open={uploadOpen} onOpenChange={setUploadOpen}>
          <DialogTrigger asChild>
            <Button size="sm">
              <Upload className="h-4 w-4 mr-1.5" />
              Import Reference Drawing
            </Button>
          </DialogTrigger>
          <DialogContent className="max-w-xl max-h-[90vh] overflow-y-auto">
            <DialogHeader>
              <DialogTitle>Import Previous Project Supplier Drawing</DialogTitle>
            </DialogHeader>
            <div className="space-y-3 py-2 text-xs">
              <div className="space-y-1">
                <Label className="text-xs">Drawing PDF</Label>
                <Input type="file" accept=".pdf,application/pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1 col-span-2">
                  <Label className="text-xs">Title / Part Name</Label>
                  <Input
                    placeholder="e.g. Wafer Stage Mounting Plate Gen1"
                    value={meta.title}
                    onChange={(e) => setMeta({ ...meta, title: e.target.value })}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Drawing Number</Label>
                  <Input
                    placeholder="e.g. DWG-MP-0900"
                    value={meta.drawing_number}
                    onChange={(e) => setMeta({ ...meta, drawing_number: e.target.value })}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Revision</Label>
                  <Input
                    placeholder="e.g. A"
                    value={meta.revision}
                    onChange={(e) => setMeta({ ...meta, revision: e.target.value })}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Approval Status</Label>
                  <Select value={meta.approval_status} onValueChange={(v) => setMeta({ ...meta, approval_status: v })}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {APPROVAL_STATUSES.map((s) => (
                        <SelectItem key={s} value={s}>
                          {s}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Approval Date</Label>
                  <Input
                    type="date"
                    value={meta.approval_date}
                    onChange={(e) => setMeta({ ...meta, approval_date: e.target.value })}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Project</Label>
                  <Input value={meta.project} onChange={(e) => setMeta({ ...meta, project: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Product</Label>
                  <Input value={meta.product} onChange={(e) => setMeta({ ...meta, product: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Machine Platform</Label>
                  <Input value={meta.platform} onChange={(e) => setMeta({ ...meta, platform: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Part Category</Label>
                  <Input value={meta.part_category} onChange={(e) => setMeta({ ...meta, part_category: e.target.value })} />
                </div>
                <div className="space-y-1 col-span-2">
                  <Label className="text-xs">Supplier</Label>
                  <Input value={meta.supplier} onChange={(e) => setMeta({ ...meta, supplier: e.target.value })} />
                </div>
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Engineering Notes</Label>
                <Textarea rows={2} value={meta.notes} onChange={(e) => setMeta({ ...meta, notes: e.target.value })} />
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setUploadOpen(false)}>
                Cancel
              </Button>
              <Button onClick={handleUpload} disabled={uploading}>
                {uploading ? 'Extracting & Indexing...' : 'Import Reference Drawing'}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap gap-2">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="h-4 w-4 absolute left-2.5 top-2.5 text-muted-foreground" />
              <Input
                className="pl-8"
                placeholder="Search drawing number, project, supplier, platform, part category..."
                value={q}
                onChange={(e) => setQ(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && load()}
              />
            </div>
            <Select value={approvalFilter} onValueChange={setApprovalFilter}>
              <SelectTrigger className="w-48">
                <SelectValue placeholder="Approval Status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Classifications</SelectItem>
                {APPROVAL_STATUSES.map((s) => (
                  <SelectItem key={s} value={s}>
                    {s}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button variant="outline" onClick={load}>
              Search
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="py-8 text-center text-sm text-muted-foreground">Loading reference drawings...</div>
          ) : docs.length === 0 ? (
            <div className="py-10 text-center text-sm text-muted-foreground">
              No reference drawings stored yet. Import historical drawings to compare against new supplier submissions.
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Drawing</TableHead>
                  <TableHead>Classification</TableHead>
                  <TableHead>Project / Platform</TableHead>
                  <TableHead>Supplier</TableHead>
                  <TableHead>Extracted Spec</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {docs.map((d) => {
                  const ef = (d.extracted_features || {}) as Record<string, unknown>
                  const mats = Array.isArray(ef.materials) ? (ef.materials as string[]).join(', ') : ''
                  return (
                    <TableRow key={d.id}>
                      <TableCell>
                        <div className="font-medium text-sm flex items-center gap-1.5">
                          <FolderKanban className="h-3.5 w-3.5 text-primary shrink-0" />
                          {d.drawing_number || d.title}
                          {d.revision ? ` Rev ${d.revision}` : ''}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {d.title} • {formatBytes(d.file_size)}
                        </div>
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant={
                            d.approval_status === 'Approved'
                              ? 'default'
                              : d.approval_status === 'Rejected'
                                ? 'destructive'
                                : 'secondary'
                          }
                          className="text-[10px]"
                        >
                          {d.approval_status || 'Reference'}
                        </Badge>
                        {d.approval_date && <div className="text-[10px] text-muted-foreground mt-0.5">{d.approval_date}</div>}
                      </TableCell>
                      <TableCell className="text-xs">
                        <div>{d.project || '—'}</div>
                        <div className="text-[11px] text-muted-foreground">
                          {[d.platform, d.part_category].filter(Boolean).join(' • ') || '—'}
                        </div>
                      </TableCell>
                      <TableCell className="text-xs">{d.supplier || '—'}</TableCell>
                      <TableCell className="text-xs">
                        <div className="font-mono text-[11px]">{mats || '—'}</div>
                        <div className="text-[10px] text-muted-foreground">{d.index_status}</div>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="flex items-center justify-end gap-1">
                          <Button
                            variant="outline"
                            size="sm"
                            className="h-7 px-2 text-xs"
                            onClick={() => api.getDocument(d.id).then(setViewing)}
                          >
                            <Eye className="h-3.5 w-3.5 mr-1" />
                            View
                          </Button>
                          <Button
                            variant="outline"
                            size="icon"
                            className="h-7 w-7"
                            title="Re-extract & re-index"
                            onClick={() =>
                              api.reindexDocument(d.id).then(() => {
                                toast.success('Reference drawing re-indexed.')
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
                              if (!window.confirm(`Delete reference '${d.drawing_number || d.title}'?`)) return
                              api.deleteDocument(d.id).then(() => {
                                toast.success('Reference deleted.')
                                load()
                              })
                            }}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Viewer Modal */}
      <Dialog open={Boolean(viewing)} onOpenChange={(o) => !o && setViewing(null)}>
        <DialogContent className="max-w-5xl max-h-[90vh] overflow-y-auto">
          {viewing && (
            <>
              <DialogHeader>
                <DialogTitle>
                  {viewing.drawing_number || viewing.title} (Rev {viewing.revision || '—'}) — {viewing.approval_status}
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
                <div className="space-y-3 max-h-[500px] overflow-y-auto text-xs">
                  <div className="font-semibold">Extracted Engineering Feature Summary</div>
                  <pre className="p-3 bg-muted rounded text-[11px] overflow-x-auto">
                    {JSON.stringify(viewing.extracted_features, null, 2)}
                  </pre>
                  {viewing.notes && (
                    <div className="border rounded p-2.5">
                      <strong>Notes:</strong> {viewing.notes}
                    </div>
                  )}
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
