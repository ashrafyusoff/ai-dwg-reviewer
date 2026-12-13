import { useEffect, useState } from 'react'
import { Edit, History, Plus, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { SeverityBadge } from '@/components/StatusBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { api } from '@/lib/api'
import type { ChecklistItem, EngineeringRule } from '@/types/api'

const EMPTY_RULE = {
  rule_code: '',
  title: '',
  category: 'Dimensions',
  check_type: 'numeric_range',
  description: '',
  applicable_products: '',
  applicable_platforms: '',
  applicable_part_categories: '',
  feature_type: 'diameter',
  feature_keyword: '',
  required_value: '',
  nominal: '',
  tol_plus: '',
  tol_minus: '',
  min_value: '',
  max_value: '',
  allowed_values: '',
  unit: 'mm',
  acceptance_criteria: '',
  mandatory: true,
  source_standard: '',
  source_revision: '',
  source_clause: '',
  severity: 'Major',
  status: 'Active',
  enabled: true,
  change_note: '',
}

export function RulesPage() {
  const [rules, setRules] = useState<EngineeringRule[]>([])
  const [checklists, setChecklists] = useState<ChecklistItem[]>([])
  const [meta, setMeta] = useState<{
    check_types: Record<string, string>
    feature_types: string[]
    required_info_fields: Record<string, string>
    severities: string[]
    categories: string[]
  } | null>(null)

  const [dialogOpen, setDialogOpen] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [form, setForm] = useState(EMPTY_RULE)

  const [historyRule, setHistoryRule] = useState<EngineeringRule | null>(null)

  // Checklist dialog
  const [clOpen, setClOpen] = useState(false)
  const [clEditId, setClEditId] = useState<number | null>(null)
  const [clForm, setClForm] = useState({ name: '', description: '', part_category: '', platform: '', rule_ids: [] as number[] })

  const load = () => {
    Promise.all([api.listRules(), api.listChecklists(), api.ruleMeta()])
      .then(([r, c, m]) => {
        setRules(r)
        setChecklists(c)
        setMeta(m)
      })
      .catch((e) => toast.error(e.message))
  }

  useEffect(() => {
    load()
  }, [])

  const openCreate = () => {
    setEditingId(null)
    setForm(EMPTY_RULE)
    setDialogOpen(true)
  }

  const openEdit = (r: EngineeringRule) => {
    setEditingId(r.id)
    setForm({
      rule_code: r.rule_code,
      title: r.title,
      category: r.category,
      check_type: r.check_type,
      description: r.description,
      applicable_products: (r.applicable_products || []).join(', '),
      applicable_platforms: (r.applicable_platforms || []).join(', '),
      applicable_part_categories: (r.applicable_part_categories || []).join(', '),
      feature_type: r.feature_type || '',
      feature_keyword: r.feature_keyword || '',
      required_value: r.required_value || '',
      nominal: r.nominal != null ? String(r.nominal) : '',
      tol_plus: r.tol_plus != null ? String(r.tol_plus) : '',
      tol_minus: r.tol_minus != null ? String(r.tol_minus) : '',
      min_value: r.min_value != null ? String(r.min_value) : '',
      max_value: r.max_value != null ? String(r.max_value) : '',
      allowed_values: (r.allowed_values || []).join(', '),
      unit: r.unit || '',
      acceptance_criteria: r.acceptance_criteria || '',
      mandatory: r.mandatory,
      source_standard: r.source_standard || '',
      source_revision: r.source_revision || '',
      source_clause: r.source_clause || '',
      severity: r.severity || 'Major',
      status: r.status || 'Active',
      enabled: r.enabled,
      change_note: '',
    })
    setDialogOpen(true)
  }

  const numOrNull = (s: string) => (s.trim() === '' ? null : Number(s))
  const csvList = (s: string) => s.split(',').map((x) => x.trim()).filter(Boolean)

  const saveRule = async () => {
    if (!form.rule_code.trim() || !form.title.trim()) {
      toast.error('Rule ID and title are required.')
      return
    }
    const payload = {
      rule_code: form.rule_code.trim().toUpperCase(),
      title: form.title.trim(),
      category: form.category,
      check_type: form.check_type,
      description: form.description,
      applicable_products: csvList(form.applicable_products),
      applicable_platforms: csvList(form.applicable_platforms),
      applicable_part_categories: csvList(form.applicable_part_categories),
      feature_type: form.feature_type,
      feature_keyword: form.feature_keyword,
      required_value: form.required_value,
      nominal: numOrNull(form.nominal),
      tol_plus: numOrNull(form.tol_plus),
      tol_minus: numOrNull(form.tol_minus),
      min_value: numOrNull(form.min_value),
      max_value: numOrNull(form.max_value),
      allowed_values: csvList(form.allowed_values),
      unit: form.unit,
      acceptance_criteria: form.acceptance_criteria,
      mandatory: form.mandatory,
      source_standard: form.source_standard,
      source_revision: form.source_revision,
      source_clause: form.source_clause,
      severity: form.severity,
      status: form.status,
      enabled: form.enabled,
      change_note: form.change_note || (editingId ? 'Updated rule' : 'Initial creation'),
    }
    try {
      if (editingId) {
        await api.updateRule(editingId, payload)
        toast.success('New rule version saved (previous versions preserved for existing reviews).')
      } else {
        await api.createRule(payload)
        toast.success('Engineering rule created.')
      }
      setDialogOpen(false)
      load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Save failed')
    }
  }

  const saveChecklist = async () => {
    if (!clForm.name.trim()) {
      toast.error('Checklist name is required.')
      return
    }
    try {
      if (clEditId) {
        await api.updateChecklist(clEditId, clForm)
        toast.success('Checklist updated.')
      } else {
        await api.createChecklist(clForm)
        toast.success('Checklist created.')
      }
      setClOpen(false)
      load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to save checklist')
    }
  }

  return (
    <div className="p-6 space-y-5 max-w-[1440px] w-full mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Engineering Rules & Checklists</h1>
          <p className="text-sm text-muted-foreground">
            Deterministic engineering rules evaluated independently of AI models. Edits create immutable rule versions.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => { setClEditId(null); setClForm({ name: '', description: '', part_category: '', platform: '', rule_ids: [] }); setClOpen(true) }}>
            <Plus className="h-4 w-4 mr-1.5" />
            New Checklist
          </Button>
          <Button size="sm" onClick={openCreate}>
            <Plus className="h-4 w-4 mr-1.5" />
            New Rule
          </Button>
        </div>
      </div>

      <Tabs defaultValue="rules">
        <TabsList>
          <TabsTrigger value="rules">Engineering Rules ({rules.length})</TabsTrigger>
          <TabsTrigger value="checklists">Checklists ({checklists.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="rules" className="mt-4">
          <Card>
            <CardContent className="pt-4">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Rule ID</TableHead>
                    <TableHead>Title & Requirement</TableHead>
                    <TableHead>Check Type</TableHead>
                    <TableHead>Applicability</TableHead>
                    <TableHead>Source Standard</TableHead>
                    <TableHead>Severity</TableHead>
                    <TableHead>Enabled</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rules.map((r) => (
                    <TableRow key={r.id} className={!r.enabled ? 'opacity-60' : ''}>
                      <TableCell className="font-mono text-xs font-semibold">
                        <div>{r.rule_code}</div>
                        <div className="text-[10px] text-muted-foreground">v{r.version}</div>
                      </TableCell>
                      <TableCell className="text-xs max-w-[280px]">
                        <div className="font-medium">{r.title}</div>
                        <div className="text-muted-foreground line-clamp-1">
                          {r.required_value || r.description}
                        </div>
                      </TableCell>
                      <TableCell className="text-xs">
                        <Badge variant="outline" className="text-[10px]">
                          {r.check_type}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {[
                          ...(r.applicable_part_categories || []),
                          ...(r.applicable_platforms || []),
                        ].join(', ') || 'All parts'}
                      </TableCell>
                      <TableCell className="text-xs">
                        <div>{r.source_standard || '—'}</div>
                        <div className="text-[10px] text-muted-foreground">
                          {[r.source_revision, r.source_clause].filter(Boolean).join(' • ')}
                        </div>
                      </TableCell>
                      <TableCell>
                        <SeverityBadge severity={r.severity} />
                      </TableCell>
                      <TableCell>
                        <Switch
                          checked={r.enabled}
                          onCheckedChange={() => api.toggleRule(r.id).then(load)}
                        />
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="flex items-center justify-end gap-1">
                          <Button variant="ghost" size="icon" className="h-7 w-7" title="Version history" onClick={() => api.getRule(r.id).then(setHistoryRule)}>
                            <History className="h-3.5 w-3.5" />
                          </Button>
                          <Button variant="ghost" size="icon" className="h-7 w-7" title="Edit (creates new version)" onClick={() => openEdit(r)}>
                            <Edit className="h-3.5 w-3.5" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            className="h-7 w-7 text-muted-foreground hover:text-destructive"
                            onClick={() => {
                              if (!window.confirm(`Delete rule ${r.rule_code}? Historical reviews remain preserved.`)) return
                              api.deleteRule(r.id).then(() => {
                                toast.success('Rule deleted.')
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
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="checklists" className="mt-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {checklists.map((cl) => (
              <Card key={cl.id}>
                <CardHeader className="pb-2">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <CardTitle className="text-base">{cl.name}</CardTitle>
                      <CardDescription className="text-xs">
                        {[cl.part_category, cl.platform].filter(Boolean).join(' • ') || 'General'} • {cl.rule_ids.length} rules
                      </CardDescription>
                    </div>
                    <div className="flex gap-1">
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        onClick={() => {
                          setClEditId(cl.id)
                          setClForm({
                            name: cl.name,
                            description: cl.description,
                            part_category: cl.part_category,
                            platform: cl.platform,
                            rule_ids: cl.rule_ids,
                          })
                          setClOpen(true)
                        }}
                      >
                        <Edit className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7 text-muted-foreground hover:text-destructive"
                        onClick={() => api.deleteChecklist(cl.id).then(load)}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="text-xs space-y-2">
                  {cl.description && <p className="text-muted-foreground">{cl.description}</p>}
                  <div className="flex flex-wrap gap-1">
                    {cl.rule_ids.map((rid) => {
                      const found = rules.find((r) => r.id === rid)
                      return (
                        <Badge key={rid} variant="secondary" className="text-[10px] font-mono">
                          {found ? found.rule_code : `#${rid}`}
                        </Badge>
                      )
                    })}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </TabsContent>
      </Tabs>

      {/* Rule Editor Modal */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{editingId ? `Edit Rule ${form.rule_code} (Creates New Version)` : 'Create Engineering Rule'}</DialogTitle>
          </DialogHeader>
          <div className="space-y-3 py-2 text-xs">
            <div className="grid grid-cols-3 gap-3">
              <div className="space-y-1">
                <Label className="text-xs">Rule ID</Label>
                <Input
                  placeholder="e.g. DIM-002"
                  disabled={Boolean(editingId)}
                  value={form.rule_code}
                  onChange={(e) => setForm({ ...form, rule_code: e.target.value })}
                />
              </div>
              <div className="space-y-1 col-span-2">
                <Label className="text-xs">Rule Title</Label>
                <Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Category</Label>
                <Select value={form.category} onValueChange={(v) => setForm({ ...form, category: v })}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {(meta?.categories ?? ['Dimensions', 'Drawing Information', 'Materials & Surface', 'Mechanical Features']).map((c) => (
                      <SelectItem key={c} value={c}>{c}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Check Type</Label>
                <Select value={form.check_type} onValueChange={(v) => setForm({ ...form, check_type: v })}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {Object.entries(meta?.check_types ?? { numeric_range: 'Numerical range' }).map(([k, lbl]) => (
                      <SelectItem key={k} value={k}>{lbl}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Severity</Label>
                <Select value={form.severity} onValueChange={(v) => setForm({ ...form, severity: v })}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {['Critical', 'Major', 'Minor', 'Info'].map((s) => (
                      <SelectItem key={s} value={s}>{s}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="space-y-1">
              <Label className="text-xs">Requirement Description</Label>
              <Textarea rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div className="space-y-1">
                <Label className="text-xs">Feature Type / Info Field</Label>
                <Input
                  placeholder="diameter, linear, roughness, thread, drawing_number..."
                  value={form.feature_type}
                  onChange={(e) => setForm({ ...form, feature_type: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Feature Keyword Filter</Label>
                <Input
                  placeholder="Optional text filter"
                  value={form.feature_keyword}
                  onChange={(e) => setForm({ ...form, feature_keyword: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Unit</Label>
                <Input placeholder="mm, inch, um, deg" value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} />
              </div>
            </div>

            <div className="grid grid-cols-5 gap-2">
              <div className="space-y-1">
                <Label className="text-xs">Nominal</Label>
                <Input type="number" step="any" value={form.nominal} onChange={(e) => setForm({ ...form, nominal: e.target.value })} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">+Tol</Label>
                <Input type="number" step="any" value={form.tol_plus} onChange={(e) => setForm({ ...form, tol_plus: e.target.value })} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">-Tol</Label>
                <Input type="number" step="any" value={form.tol_minus} onChange={(e) => setForm({ ...form, tol_minus: e.target.value })} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Min</Label>
                <Input type="number" step="any" value={form.min_value} onChange={(e) => setForm({ ...form, min_value: e.target.value })} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Max</Label>
                <Input type="number" step="any" value={form.max_value} onChange={(e) => setForm({ ...form, max_value: e.target.value })} />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label className="text-xs">Required Value (Display / Exact)</Label>
                <Input value={form.required_value} onChange={(e) => setForm({ ...form, required_value: e.target.value })} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Allowed Values (comma-separated)</Label>
                <Input
                  placeholder="e.g. SUS304, SUS316L, A6061-T6"
                  value={form.allowed_values}
                  onChange={(e) => setForm({ ...form, allowed_values: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Applicable Part Categories (CSV)</Label>
                <Input
                  placeholder="Blank = all parts"
                  value={form.applicable_part_categories}
                  onChange={(e) => setForm({ ...form, applicable_part_categories: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Applicable Platforms (CSV)</Label>
                <Input
                  placeholder="Blank = all platforms"
                  value={form.applicable_platforms}
                  onChange={(e) => setForm({ ...form, applicable_platforms: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Source Standard</Label>
                <Input value={form.source_standard} onChange={(e) => setForm({ ...form, source_standard: e.target.value })} />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="space-y-1">
                  <Label className="text-xs">Revision</Label>
                  <Input value={form.source_revision} onChange={(e) => setForm({ ...form, source_revision: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs">Clause / Page</Label>
                  <Input value={form.source_clause} onChange={(e) => setForm({ ...form, source_clause: e.target.value })} />
                </div>
              </div>
            </div>

            <div className="flex items-center gap-6 pt-1">
              <label className="flex items-center gap-2 cursor-pointer">
                <Checkbox checked={form.mandatory} onCheckedChange={(v) => setForm({ ...form, mandatory: Boolean(v) })} />
                Mandatory (missing value triggers FAIL)
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <Checkbox checked={form.enabled} onCheckedChange={(v) => setForm({ ...form, enabled: Boolean(v) })} />
                Rule Enabled
              </label>
            </div>

            {editingId && (
              <div className="space-y-1">
                <Label className="text-xs">Version Change Note</Label>
                <Input
                  placeholder="Describe why this rule was revised..."
                  value={form.change_note}
                  onChange={(e) => setForm({ ...form, change_note: e.target.value })}
                />
              </div>
            )}
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)}>Cancel</Button>
            <Button onClick={saveRule}>{editingId ? 'Save New Version' : 'Create Rule'}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Rule Version History Modal */}
      <Dialog open={Boolean(historyRule)} onOpenChange={(o) => !o && setHistoryRule(null)}>
        <DialogContent className="max-w-xl max-h-[85vh] overflow-y-auto">
          {historyRule && (
            <>
              <DialogHeader>
                <DialogTitle>Rule Revision History — {historyRule.rule_code}</DialogTitle>
              </DialogHeader>
              <div className="space-y-2.5 text-xs">
                {(historyRule.versions ?? []).map((v) => (
                  <div key={v.id} className="border rounded p-3 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">
                        Version {v.version} — {v.title}
                      </span>
                      {v.id === historyRule.current_version_id && <Badge className="text-[10px]">Current</Badge>}
                    </div>
                    <div className="text-muted-foreground">
                      Req: {v.required_value || v.description} • Standard: {v.source_standard} {v.source_revision} {v.source_clause}
                    </div>
                    {v.change_note && <div className="text-primary">Note: {v.change_note}</div>}
                  </div>
                ))}
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* Checklist Modal */}
      <Dialog open={clOpen} onOpenChange={setClOpen}>
        <DialogContent className="max-w-lg max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{clEditId ? 'Edit Engineering Checklist' : 'Create Engineering Checklist'}</DialogTitle>
          </DialogHeader>
          <div className="space-y-3 py-2 text-xs">
            <div className="space-y-1">
              <Label className="text-xs">Checklist Name</Label>
              <Input value={clForm.name} onChange={(e) => setClForm({ ...clForm, name: e.target.value })} />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Input
                placeholder="Part Category"
                value={clForm.part_category}
                onChange={(e) => setClForm({ ...clForm, part_category: e.target.value })}
              />
              <Input
                placeholder="Machine Platform"
                value={clForm.platform}
                onChange={(e) => setClForm({ ...clForm, platform: e.target.value })}
              />
            </div>
            <Textarea
              rows={2}
              placeholder="Description"
              value={clForm.description}
              onChange={(e) => setClForm({ ...clForm, description: e.target.value })}
            />
            <div className="space-y-1.5">
              <Label className="text-xs">Included Rules</Label>
              <div className="border rounded p-2 max-h-52 overflow-y-auto space-y-1">
                {rules.map((r) => (
                  <label key={r.id} className="flex items-center gap-2 p-1 hover:bg-secondary/50 rounded cursor-pointer">
                    <Checkbox
                      checked={clForm.rule_ids.includes(r.id)}
                      onCheckedChange={() =>
                        setClForm({
                          ...clForm,
                          rule_ids: clForm.rule_ids.includes(r.id)
                            ? clForm.rule_ids.filter((x) => x !== r.id)
                            : [...clForm.rule_ids, r.id],
                        })
                      }
                    />
                    <span className="font-mono font-semibold">{r.rule_code}</span>
                    <span className="truncate">{r.title}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setClOpen(false)}>Cancel</Button>
            <Button onClick={saveChecklist}>Save Checklist</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
