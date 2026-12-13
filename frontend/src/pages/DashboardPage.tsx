import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardList,
  Database,
  FilePlus2,
  FileWarning,
  Hourglass,
  Sparkles,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { toast } from 'sonner'
import { StatusBadge } from '@/components/StatusBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api } from '@/lib/api'
import type { DashboardData } from '@/types/api'

const STATUS_BAR_COLORS: Record<string, string> = {
  PASS: '#16a34a',
  FAIL: '#dc2626',
  DOUBLE_CHECK: '#d97706',
  NOT_CHECKED: '#64748b',
}

export function DashboardPage() {
  const [data, setData] = useState<DashboardData | null>(null)
  const [quota, setQuota] = useState<{ used: number; limit: number; full: boolean } | null>(null)
  const [loading, setLoading] = useState(true)
  const [installingSample, setInstallingSample] = useState(false)

  const load = () => {
    setLoading(true)
    Promise.all([api.dashboard(), api.reviewQuota()])
      .then(([d, q]) => {
        setData(d)
        setQuota(q)
      })
      .catch((e) => toast.error(e.message))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [])

  const installSample = async () => {
    setInstallingSample(true)
    try {
      await api.installSampleDataset()
      toast.success('Fictional sample standard, approved reference drawing, and lesson learned installed.')
      load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to install sample data')
    } finally {
      setInstallingSample(false)
    }
  }

  if (loading && !data) {
    return <div className="p-6 text-sm text-muted-foreground">Loading dashboard...</div>
  }

  const kpis = data?.kpis ?? {
    total_reviews: 0,
    completed_reviews: 0,
    requiring_attention: 0,
    failed_reviews: 0,
    pending_verification: 0,
    in_progress: 0,
  }
  const lib = data?.library_counts ?? { standards: 0, references: 0, active_rules: 0, lessons: 0 }

  return (
    <div className="p-6 space-y-6 max-w-[1440px] w-full mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Engineering Review Dashboard</h1>
          <p className="text-sm text-muted-foreground">
            Overview of local mechanical drawing reviews, engineering findings, and knowledge base coverage.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {quota && (
            <Link to="/history">
              <Badge variant={quota.full ? 'destructive' : 'secondary'} className="text-xs px-2.5 py-1">
                Containers: {quota.used} / {quota.limit}
              </Badge>
            </Link>
          )}
          {lib.standards === 0 && (
            <Button variant="outline" size="sm" onClick={installSample} disabled={installingSample}>
              <Sparkles className="h-4 w-4 mr-1.5" />
              {installingSample ? 'Installing...' : 'Load Fictional Sample Data'}
            </Button>
          )}
          <Link to="/reviews/new">
            <Button size="sm">
              <FilePlus2 className="h-4 w-4 mr-1.5" />
              New Drawing Review
            </Button>
          </Link>
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Total Reviews</span>
              <ClipboardList className="h-4 w-4 text-muted-foreground" />
            </CardDescription>
            <CardTitle className="text-2xl tabular-nums">{kpis.total_reviews}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            {lib.standards} standards • {lib.references} refs • {lib.active_rules} rules
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Completed</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            </CardDescription>
            <CardTitle className="text-2xl tabular-nums">{kpis.completed_reviews}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">{kpis.in_progress} in progress / draft</CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Requiring Attention</span>
              <AlertTriangle className="h-4 w-4 text-amber-600" />
            </CardDescription>
            <CardTitle className="text-2xl tabular-nums">{kpis.requiring_attention}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">Open FAIL or DOUBLE-CHECK items</CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Failed Runs</span>
              <FileWarning className="h-4 w-4 text-red-600" />
            </CardDescription>
            <CardTitle className="text-2xl tabular-nums">{kpis.failed_reviews}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">Processing or AI API errors</CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Pending Verification</span>
              <Hourglass className="h-4 w-4 text-blue-600" />
            </CardDescription>
            <CardTitle className="text-2xl tabular-nums">{kpis.pending_verification}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">Awaiting human sign-off</CardContent>
        </Card>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium">Review Finding Status Distribution</CardTitle>
          </CardHeader>
          <CardContent className="h-52">
            {data && data.status_distribution.some((d) => d.count > 0) ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.status_distribution} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                    {data.status_distribution.map((entry) => (
                      <Cell key={entry.status} fill={STATUS_BAR_COLORS[entry.status] ?? '#1e3a5f'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
                Complete a drawing review to view status distribution.
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium">Review History Over Time</CardTitle>
          </CardHeader>
          <CardContent className="h-52">
            {data && data.history_over_time.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.history_over_time} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Line type="monotone" dataKey="completed" stroke="#1e3a5f" strokeWidth={2} name="Completed" />
                  <Line type="monotone" dataKey="failed" stroke="#dc2626" strokeWidth={1.5} name="Failed" />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
                No review history recorded yet.
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium">Common Supplier Drawing Issues</CardTitle>
          </CardHeader>
          <CardContent className="h-52">
            {data && data.common_issues.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.common_issues} layout="vertical" margin={{ top: 4, right: 12, left: 12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
                  <YAxis type="category" dataKey="category" width={115} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#2563eb" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
                No failed or double-check issues logged yet.
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Recent Reviews & Recent Findings */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="lg:col-span-2">
          <CardHeader className="pb-2 flex flex-row items-center justify-between">
            <div>
              <CardTitle className="text-base">Recent Drawing Reviews</CardTitle>
              <CardDescription>Click any review to open the split-screen verification workspace.</CardDescription>
            </div>
            <Link to="/history" className="text-xs text-primary hover:underline flex items-center gap-1">
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </CardHeader>
          <CardContent>
            {data && data.recent_reviews.length > 0 ? (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Drawing</TableHead>
                    <TableHead>Part / Supplier</TableHead>
                    <TableHead>Agent</TableHead>
                    <TableHead>Findings</TableHead>
                    <TableHead>Decision</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.recent_reviews.map((r) => (
                    <TableRow key={r.id}>
                      <TableCell className="font-medium">
                        <Link to={`/reviews/${r.id}`} className="text-primary hover:underline">
                          {r.drawing_number}
                          {r.drawing_revision ? ` Rev ${r.drawing_revision}` : ''}
                        </Link>
                        <div className="text-[11px] text-muted-foreground">{r.review_date}</div>
                      </TableCell>
                      <TableCell className="text-xs">
                        <div>{r.part_category || '—'}</div>
                        <div className="text-muted-foreground">{r.supplier || '—'}</div>
                      </TableCell>
                      <TableCell className="text-xs">
                        <div className="capitalize">{r.provider || '—'}</div>
                        <div className="text-[11px] text-muted-foreground">{r.ai_mode}</div>
                      </TableCell>
                      <TableCell className="text-xs tabular-nums">
                        {r.status === 'failed' ? (
                          <span className="text-red-600 font-medium">Run Failed</span>
                        ) : (
                          <div className="flex gap-1.5">
                            <span className="text-emerald-700 font-medium">{r.counts.pass}P</span>
                            <span className="text-red-700 font-medium">{r.counts.fail}F</span>
                            <span className="text-amber-700 font-medium">{r.counts.double_check}DC</span>
                          </div>
                        )}
                      </TableCell>
                      <TableCell className="text-xs">{r.final_decision || 'Pending'}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <div className="py-10 text-center space-y-3">
                <Database className="h-8 w-8 mx-auto text-muted-foreground/60" />
                <p className="text-sm text-muted-foreground">No drawing reviews yet. Start by uploading a supplier PDF.</p>
                <div className="flex justify-center gap-2">
                  <Link to="/reviews/new">
                    <Button size="sm">Start First Review</Button>
                  </Link>
                  <Button variant="outline" size="sm" onClick={installSample} disabled={installingSample}>
                    Load Fictional Sample Dataset
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Recent Engineering Findings</CardTitle>
            <CardDescription>Latest FAIL and DOUBLE-CHECK items</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {data && data.recent_findings.length > 0 ? (
              data.recent_findings.map((f) => (
                <Link
                  key={f.id}
                  to={`/reviews/${f.review_id}`}
                  className="block p-2.5 rounded-md border hover:bg-secondary/60 transition-colors"
                >
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className="text-xs font-medium truncate">{f.drawing_number}</span>
                    <StatusBadge status={f.status} compact />
                  </div>
                  <div className="text-xs font-medium line-clamp-1">{f.inspection_item}</div>
                  <div className="text-[11px] text-muted-foreground line-clamp-1 mt-0.5">{f.drawing_result}</div>
                </Link>
              ))
            ) : (
              <div className="py-8 text-center text-xs text-muted-foreground">No findings requiring attention.</div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
