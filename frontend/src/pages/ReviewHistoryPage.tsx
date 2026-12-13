import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Download, ExternalLink, FilePlus2, Search, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api } from '@/lib/api'
import type { ReviewSummary } from '@/types/api'

export function ReviewHistoryPage() {
  const [reviews, setReviews] = useState<ReviewSummary[]>([])
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('all')
  const [provider, setProvider] = useState('all')
  const [loading, setLoading] = useState(true)

  const load = () => {
    setLoading(true)
    const params: Record<string, string> = {}
    if (q.trim()) params.q = q.trim()
    if (status !== 'all') params.status = status
    if (provider !== 'all') params.provider = provider
    api
      .listReviews(params)
      .then(setReviews)
      .catch((e) => toast.error(e.message))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [status, provider])

  const remove = async (id: number) => {
    if (!window.confirm('Delete this review record?')) return
    try {
      await api.deleteReview(id)
      toast.success('Review deleted.')
      load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Delete failed')
    }
  }

  return (
    <div className="p-6 space-y-5 max-w-[1440px] w-full mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Review History</h1>
          <p className="text-sm text-muted-foreground">
            All locally stored drawing reviews, pinned rule versions, verification notes, and PDF reports.
          </p>
        </div>
        <Link to="/reviews/new">
          <Button size="sm">
            <FilePlus2 className="h-4 w-4 mr-1.5" />
            New Drawing Review
          </Button>
        </Link>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="h-4 w-4 absolute left-2.5 top-2.5 text-muted-foreground" />
              <Input
                className="pl-8"
                placeholder="Search drawing number, project, supplier, part..."
                value={q}
                onChange={(e) => setQ(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && load()}
              />
            </div>
            <Select value={status} onValueChange={setStatus}>
              <SelectTrigger className="w-36">
                <SelectValue placeholder="Status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Statuses</SelectItem>
                <SelectItem value="completed">Completed</SelectItem>
                <SelectItem value="processing">Processing</SelectItem>
                <SelectItem value="failed">Failed</SelectItem>
                <SelectItem value="draft">Draft</SelectItem>
              </SelectContent>
            </Select>
            <Select value={provider} onValueChange={setProvider}>
              <SelectTrigger className="w-36">
                <SelectValue placeholder="Agent" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Agents</SelectItem>
                <SelectItem value="gemini">Gemini</SelectItem>
                <SelectItem value="deepseek">DeepSeek</SelectItem>
                <SelectItem value="azure">Azure AI</SelectItem>
                <SelectItem value="rules_only">Rules Only</SelectItem>
              </SelectContent>
            </Select>
            <Button variant="outline" onClick={load}>
              Search
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="py-8 text-center text-sm text-muted-foreground">Loading reviews...</div>
          ) : reviews.length === 0 ? (
            <div className="py-10 text-center text-sm text-muted-foreground">No drawing reviews found.</div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>ID / Drawing</TableHead>
                  <TableHead>Project / Platform</TableHead>
                  <TableHead>Supplier</TableHead>
                  <TableHead>AI Agent</TableHead>
                  <TableHead>Results</TableHead>
                  <TableHead>Final Decision</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {reviews.map((r) => (
                  <TableRow key={r.id}>
                    <TableCell>
                      <Link to={`/reviews/${r.id}`} className="font-medium text-primary hover:underline">
                        #{r.id} — {r.drawing_number || r.file_name}
                        {r.drawing_revision ? ` Rev ${r.drawing_revision}` : ''}
                      </Link>
                      <div className="text-[11px] text-muted-foreground">
                        {r.review_date} • {r.reviewer || 'No reviewer'}
                      </div>
                    </TableCell>
                    <TableCell className="text-xs">
                      <div>{r.project || '—'}</div>
                      <div className="text-muted-foreground">
                        {[r.platform, r.part_category].filter(Boolean).join(' • ') || '—'}
                      </div>
                    </TableCell>
                    <TableCell className="text-xs">{r.supplier || '—'}</TableCell>
                    <TableCell className="text-xs">
                      <div className="capitalize font-medium">{r.provider || '—'}</div>
                      <div className="text-[11px] text-muted-foreground truncate max-w-[160px]">
                        {r.model || r.ai_mode}
                      </div>
                    </TableCell>
                    <TableCell className="text-xs">
                      {r.status !== 'completed' ? (
                        <Badge variant={r.status === 'failed' ? 'destructive' : 'secondary'} className="text-[10px] capitalize">
                          {r.status}
                        </Badge>
                      ) : (
                        <div className="flex gap-1.5 tabular-nums font-medium">
                          <span className="text-emerald-700">{r.counts.pass}P</span>
                          <span className="text-red-700">{r.counts.fail}F</span>
                          <span className="text-amber-700">{r.counts.double_check}DC</span>
                          <span className="text-slate-500">{r.counts.not_checked}NC</span>
                        </div>
                      )}
                    </TableCell>
                    <TableCell className="text-xs">{r.final_decision || 'Pending'}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex items-center justify-end gap-1">
                        <Link to={`/reviews/${r.id}`}>
                          <Button variant="outline" size="sm" className="h-7 px-2 text-xs">
                            <ExternalLink className="h-3.5 w-3.5 mr-1" />
                            Open
                          </Button>
                        </Link>
                        {r.status === 'completed' && (
                          <a href={api.reportDownloadUrl(r.id)} target="_blank" rel="noreferrer">
                            <Button variant="outline" size="icon" className="h-7 w-7" title="Download PDF Report">
                              <Download className="h-3.5 w-3.5" />
                            </Button>
                          </a>
                        )}
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-7 w-7 text-muted-foreground hover:text-destructive"
                          onClick={() => remove(r.id)}
                          title="Delete review"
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
    </div>
  )
}
