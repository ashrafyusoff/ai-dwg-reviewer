import type {
  AgentInfo,
  AppSettingsResponse,
  AuthStatus,
  ChecklistItem,
  DashboardData,
  DrawingInfo,
  EngineeringRule,
  FindingItem,
  LessonItem,
  LibraryDocument,
  ReviewDetail,
  ReviewQuotaInfo,
  ReviewSummary,
} from '@/types/api'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init)
  if (!res.ok) {
    let msg = `Request failed (${res.status})`
    try {
      const data = await res.json()
      if (data?.detail) msg = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
    } catch {
      const txt = await res.text()
      if (txt) msg = txt.slice(0, 300)
    }
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

const jsonInit = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: body !== undefined ? JSON.stringify(body) : undefined,
})

export const api = {
  health: () => request<{ status: string; app: string; version: string; data_dir: string }>('/api/health'),
  authMe: () => request<AuthStatus>('/api/auth/me'),
  localLogin: (name: string, email: string) =>
    request<AuthStatus>('/api/auth/local-login', jsonInit('POST', { name, email })),
  googleTokenLogin: (credential: string) =>
    request<AuthStatus>('/api/auth/google/token', jsonInit('POST', { credential })),
  updateProfile: (data: { name?: string }) => request<AuthStatus>('/api/auth/profile', jsonInit('PUT', data)),
  updateGoogleAuthConfig: (data: {
    client_id?: string
    require_login?: boolean
    clear_credentials?: boolean
  }) => request<AuthStatus>('/api/auth/google/config', jsonInit('PUT', data)),
  logout: () => request<{ ok: boolean }>('/api/auth/logout', { method: 'POST' }),
  dashboard: () => request<DashboardData>('/api/dashboard'),

  // Drawings
  uploadDrawing: (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return request<DrawingInfo>('/api/drawings/upload', { method: 'POST', body: fd })
  },
  deleteDrawing: (id: number) => request<{ deleted: boolean }>(`/api/drawings/${id}`, { method: 'DELETE' }),
  drawingPageUrl: (id: number, page: number, dpi = 150) => `/api/drawings/${id}/page/${page}?dpi=${dpi}`,
  drawingFileUrl: (id: number) => `/api/drawings/${id}/file`,

  // Knowledge Library (Standards & Reference Drawings)
  listDocuments: (params?: Record<string, string>) => {
    const qs = params ? '?' + new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString() : ''
    return request<LibraryDocument[]>(`/api/documents${qs}`)
  },
  getDocument: (id: number) => request<LibraryDocument>(`/api/documents/${id}`),
  uploadDocument: (formData: FormData) => request<LibraryDocument>('/api/documents', { method: 'POST', body: formData }),
  updateDocument: (id: number, data: Partial<LibraryDocument>) =>
    request<LibraryDocument>(`/api/documents/${id}`, jsonInit('PATCH', data)),
  reindexDocument: (id: number) => request<LibraryDocument>(`/api/documents/${id}/reindex`, { method: 'POST' }),
  deleteDocument: (id: number) => request<{ deleted: boolean }>(`/api/documents/${id}`, { method: 'DELETE' }),
  documentPageUrl: (id: number, page: number, dpi = 140) => `/api/documents/${id}/page/${page}?dpi=${dpi}`,
  documentFileUrl: (id: number) => `/api/documents/${id}/file`,
  searchKnowledge: (payload: {
    query: string
    library?: string
    product?: string
    platform?: string
    part_category?: string
    top_k?: number
  }) =>
    request<{ chunks: ReviewDetail['retrieved_references']; lessons: Record<string, unknown>[] }>(
      '/api/knowledge/search',
      jsonInit('POST', payload),
    ),

  // Lessons Learned
  listLessons: (q?: string) => request<LessonItem[]>(`/api/lessons${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  createLesson: (data: Omit<LessonItem, 'id' | 'created_at'>) => request<LessonItem>('/api/lessons', jsonInit('POST', data)),
  updateLesson: (id: number, data: Omit<LessonItem, 'id' | 'created_at'>) =>
    request<LessonItem>(`/api/lessons/${id}`, jsonInit('PATCH', data)),
  deleteLesson: (id: number) => request<{ deleted: boolean }>(`/api/lessons/${id}`, { method: 'DELETE' }),

  // Rules & Checklists
  ruleMeta: () =>
    request<{
      check_types: Record<string, string>
      feature_types: string[]
      required_info_fields: Record<string, string>
      severities: string[]
      categories: string[]
    }>('/api/rules/meta'),
  listRules: (params?: { q?: string; category?: string }) => {
    const qs = params ? '?' + new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][]).toString() : ''
    return request<EngineeringRule[]>(`/api/rules${qs}`)
  },
  getRule: (id: number) => request<EngineeringRule>(`/api/rules/${id}`),
  createRule: (data: Record<string, unknown>) => request<EngineeringRule>('/api/rules', jsonInit('POST', data)),
  updateRule: (id: number, data: Record<string, unknown>) => request<EngineeringRule>(`/api/rules/${id}`, jsonInit('PUT', data)),
  toggleRule: (id: number) => request<EngineeringRule>(`/api/rules/${id}/toggle`, { method: 'PATCH' }),
  deleteRule: (id: number) => request<{ deleted: boolean }>(`/api/rules/${id}`, { method: 'DELETE' }),

  listChecklists: () => request<ChecklistItem[]>('/api/checklists'),
  createChecklist: (data: Omit<ChecklistItem, 'id' | 'created_at'>) =>
    request<ChecklistItem>('/api/checklists', jsonInit('POST', data)),
  updateChecklist: (id: number, data: Omit<ChecklistItem, 'id' | 'created_at'>) =>
    request<ChecklistItem>(`/api/checklists/${id}`, jsonInit('PUT', data)),
  deleteChecklist: (id: number) => request<{ deleted: boolean }>(`/api/checklists/${id}`, { method: 'DELETE' }),

  // AI Agents
  listAgents: () => request<AgentInfo[]>('/api/agents'),
  updateAgent: (provider: string, data: Record<string, unknown>) =>
    request<AgentInfo>(`/api/agents/${provider}`, jsonInit('PUT', data)),
  setDefaultAgent: (provider: string) =>
    request<{ default_provider: string }>(`/api/agents/${provider}/default`, { method: 'POST' }),
  testAgent: (provider: string) =>
    request<{ ok: boolean; message: string; models: string[]; agent: AgentInfo }>(`/api/agents/${provider}/test`, {
      method: 'POST',
    }),
  listAgentModels: (provider: string) => request<{ models: string[] }>(`/api/agents/${provider}/models`),

  // Reviews
  reviewQuota: () => request<ReviewQuotaInfo>('/api/reviews/quota'),
  listReviews: (params?: Record<string, string>) => {
    const qs = params ? '?' + new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString() : ''
    return request<ReviewSummary[]>(`/api/reviews${qs}`)
  },
  createReview: (data: Record<string, unknown>) => request<ReviewDetail>('/api/reviews', jsonInit('POST', data)),
  startReview: (id: number, data?: { provider?: string; ai_mode?: string }) =>
    request<ReviewDetail>(`/api/reviews/${id}/start`, jsonInit('POST', data ?? {})),
  getReview: (id: number) => request<ReviewDetail>(`/api/reviews/${id}`),
  updateReview: (id: number, data: Record<string, unknown>) =>
    request<ReviewDetail>(`/api/reviews/${id}`, jsonInit('PATCH', data)),
  deleteReview: (id: number) => request<{ deleted: boolean }>(`/api/reviews/${id}`, { method: 'DELETE' }),
  updateFinding: (reviewId: number, findingId: number, data: Record<string, unknown>) =>
    request<FindingItem>(`/api/reviews/${reviewId}/findings/${findingId}`, jsonInit('PATCH', data)),
  addManualFinding: (reviewId: number, data: Record<string, unknown>) =>
    request<FindingItem>(`/api/reviews/${reviewId}/findings`, jsonInit('POST', data)),
  generateReport: (reviewId: number) =>
    request<{ generated: boolean; file_name: string; report_path: string; download_url: string }>(
      `/api/reviews/${reviewId}/report`,
      { method: 'POST' },
    ),
  reportDownloadUrl: (reviewId: number) => `/api/reviews/${reviewId}/report`,
  uploadRevision: (
    reviewId: number,
    data: { drawing_id: number; drawing_revision?: string; provider?: string; ai_mode?: string; auto_start?: boolean },
  ) => request<ReviewDetail>(`/api/reviews/${reviewId}/revisions`, jsonInit('POST', data)),
  revisionReportUrl: (reviewId: number, revId: number) => `/api/reviews/${reviewId}/revisions/${revId}/report`,

  // Metadata Options & Settings
  metadataOptions: () => request<Record<string, string[]>>('/api/metadata/options'),
  getSettings: () => request<AppSettingsResponse>('/api/settings'),
  patchSettings: (section: string, values: Record<string, unknown>) =>
    request<AppSettingsResponse>('/api/settings', jsonInit('PATCH', { section, values })),
  installSampleDataset: () =>
    request<{ standard_id: number; reference_id: number; lesson_id: number; sample_supplier_pdf: string }>(
      '/api/settings/install-sample-dataset',
      { method: 'POST' },
    ),
  auditLogs: (limit = 50) =>
    request<{ id: number; entity: string; entity_id: number | null; action: string; detail: Record<string, unknown>; created_at: string }[]>(
      `/api/settings/audit-logs?limit=${limit}`,
    ),
}

export function formatBytes(bytes: number): string {
  if (!bytes) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  const i = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1)
  return `${(bytes / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`
}
