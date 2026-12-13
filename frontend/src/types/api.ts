export type ReviewFindingStatus = 'PASS' | 'FAIL' | 'DOUBLE_CHECK' | 'NOT_CHECKED'

export interface FindingCounts {
  total: number
  pass: number
  fail: number
  double_check: number
  not_checked: number
  resolved?: number
  accepted?: number
  rejected?: number
}

export interface DashboardData {
  kpis: {
    total_reviews: number
    completed_reviews: number
    requiring_attention: number
    failed_reviews: number
    pending_verification: number
    in_progress: number
  }
  library_counts: {
    standards: number
    references: number
    active_rules: number
    lessons: number
  }
  status_distribution: { status: string; label: string; count: number }[]
  history_over_time: { date: string; total: number; completed: number; failed: number }[]
  common_issues: { category: string; count: number }[]
  recent_reviews: {
    id: number
    drawing_number: string
    drawing_revision: string
    part_category: string
    supplier: string
    project: string
    provider: string
    model: string
    ai_mode: string
    status: string
    final_decision: string
    review_date: string
    counts: FindingCounts
  }[]
  recent_findings: {
    id: number
    review_id: number
    drawing_number: string
    inspection_item: string
    category: string
    status: ReviewFindingStatus
    severity: string
    drawing_result: string
    resolved: boolean
  }[]
}

export interface DrawingInfo {
  id: number
  file_name: string
  file_size: number
  sha256?: string
  page_count: number
  page_sizes: { page: number; width_pt: number; height_pt: number; rotation: number }[]
  file_exists: boolean
  uploaded_at?: string | null
}

export interface AgentInfo {
  provider: 'gemini' | 'azure'
  display_name: string
  vendor: string
  tier_badge: string
  free_tier_status: string
  usage_remark: string
  description: string
  key_url: string
  suggested_models: string[]
  fields: string[]
  enabled: boolean
  is_default: boolean
  model: string
  endpoint: string
  api_version: string
  api_style: string
  supports_vision: boolean
  has_api_key: boolean
  api_key_masked: string
  api_key_source: string
  capabilities: {
    vision?: boolean
    native_pdf?: boolean
    json_mode?: boolean
    max_images?: number
    notes?: string[]
  }
  last_status: string
  last_error: string
  last_tested_at: string | null
}

export interface LibraryDocument {
  id: number
  library: 'standard' | 'reference'
  doc_type: string
  title: string
  doc_number: string
  revision: string
  category: string
  product: string
  platform: string
  part_category: string
  supplier: string
  project: string
  drawing_number: string
  approval_status: string
  approval_date: string
  effective_date: string
  notes: string
  tags: string[]
  file_name: string
  file_size: number
  page_count: number
  file_exists: boolean
  index_status: string
  index_error: string
  extracted_features: Record<string, unknown>
  chunk_count: number
  chunks?: { id: number; page: number; heading: string; text: string }[]
  created_at: string | null
  updated_at: string | null
}

export interface LessonItem {
  id: number
  title: string
  product: string
  platform: string
  part_category: string
  supplier: string
  drawing_number: string
  original_issue: string
  problem_description: string
  root_cause: string
  supplier_correction: string
  final_decision: string
  lessons_learned: string
  source_review_id: number | null
  created_at: string | null
}

export interface RuleVersionItem {
  id: number
  version: number
  title: string
  category: string
  check_type: string
  description: string
  applicable_products: string[]
  applicable_platforms: string[]
  applicable_part_categories: string[]
  feature_type: string
  feature_keyword: string
  required_value: string
  nominal: number | null
  tol_plus: number | null
  tol_minus: number | null
  min_value: number | null
  max_value: number | null
  allowed_values: string[]
  unit: string
  acceptance_criteria: string
  mandatory: boolean
  source_standard: string
  source_revision: string
  source_clause: string
  severity: string
  status: string
  change_note: string
  created_at: string | null
}

export interface EngineeringRule extends RuleVersionItem {
  rule_code: string
  current_version_id: number | null
  enabled: boolean
  version_count: number
  versions?: RuleVersionItem[]
}

export interface ChecklistItem {
  id: number
  name: string
  description: string
  part_category: string
  platform: string
  rule_ids: number[]
  created_at: string | null
}

export interface FindingItem {
  id: number
  review_id: number
  seq: number
  run: number
  source: string
  category: string
  inspection_item: string
  requirement: string
  drawing_result: string
  extracted_value: string
  evidence_text: string
  evidence_type: string
  status: ReviewFindingStatus
  system_status: ReviewFindingStatus
  explanation: string
  recommendation: string
  severity: string
  extraction_confidence: number | null
  compliance_confidence: number | null
  page: number | null
  bbox: number[] | null
  region_description: string
  rule_id: number | null
  rule_version_id: number | null
  rule_code: string
  reference_doc_ids: number[]
  reference_text: string
  provider: string
  reviewer_decision: 'pending' | 'accepted' | 'rejected'
  reviewer_comment: string
  corrected_value: string
  resolved: boolean
  status_overridden: boolean
  updated_at: string | null
}

export interface ReviewRevisionItem {
  id: number
  review_id: number
  revision_seq: number
  drawing_revision: string
  drawing_id: number | null
  file_name: string
  review_date: string
  provider: string
  model: string
  ai_mode: string
  status: string
  counts: FindingCounts
  reviewer_comments: string
  final_assessment: string
  final_decision: string
  has_report: boolean
  created_at: string | null
}

export interface ReviewQuotaInfo {
  owner_id: string
  used: number
  limit: number
  remaining: number
  full: boolean
  oldest_review_id: number | null
  reviews: ReviewSummary[]
}

export interface ReviewSummary {
  id: number
  owner_id?: string
  revision_seq?: number
  revision_count?: number
  unverified_count?: number
  drawing_id: number | null
  file_name: string
  page_count: number
  product: string
  platform: string
  part_category: string
  part_description: string
  supplier: string
  project: string
  drawing_number: string
  drawing_revision: string
  review_date: string
  reviewer: string
  provider: string
  model: string
  ai_mode: 'ai' | 'rules_only' | 'test_mode'
  status: 'draft' | 'processing' | 'completed' | 'failed'
  progress: number
  progress_message: string
  error: string
  final_decision: string
  report_exists: boolean
  report_generated_at: string | null
  is_benchmark: boolean
  counts: FindingCounts
  created_at: string | null
  completed_at: string | null
}

export interface ReviewDetail extends ReviewSummary {
  drawing: DrawingInfo | null
  selected_standard_ids: number[]
  selected_reference_ids: number[]
  selected_checklist_ids: number[]
  auto_include_applicable: boolean
  run_log: { ts: string; progress: number; message: string }[]
  extraction_summary: {
    pages?: { page: number; width_pt: number; height_pt: number; rotation: number; text_chars: number; ocr_used: boolean; run_count: number }[]
    feature_counts?: Record<string, number>
    title_block?: Record<string, { value: string; page: number; confidence: number; source: string }>
    units?: { value: string | null; evidence: string; confidence: number }
    general_tolerance?: { value: string | null; standard: string; class: string; confidence: number }
    projection?: string | null
    materials?: string[]
    surface_treatments?: string[]
    ocr_pages?: number[]
    warnings?: string[]
    feature_total?: number
  }
  retrieved_references: {
    chunk_id?: number
    document_id?: number | null
    lesson_id?: number
    title: string
    doc_number: string
    revision: string
    library: string
    doc_type?: string
    approval_status?: string
    page: number | null
    heading: string
    text: string
    score: number
    keyword_score?: number
    semantic_score?: number
    inclusion: string
  }[]
  reference_comparison: {
    document_id?: number
    reference_drawing: string
    approval_status?: string
    feature: string
    current_drawing: string
    reference_value: string
    difference_type: string
    attention_needed: boolean
    explanation: string
  }[]
  ai_summary: string
  ai_usage: Record<string, unknown>
  reviewer_comments: string
  final_assessment: string
  findings: FindingItem[]
  revisions?: ReviewRevisionItem[]
  benchmark?: {
    has_benchmark: boolean
    total_expected: number
    matched: number
    recall: number | null
    details: {
      index: number
      description: string
      expected_status: string
      detected: boolean
      matched_finding_status: string | null
      matched_item: string | null
    }[]
  } | null
}

export interface AppSettingsResponse {
  app_name: string
  app_version: string
  settings: {
    general: {
      default_provider: string
      theme: 'light' | 'dark'
      company_name: string
      default_reviewer: string
      max_reviews_per_user: number
      require_login?: boolean
    }
    pdf: {
      viewer_dpi: number
      viewer_hires_dpi: number
      ocr_mode: 'auto' | 'always' | 'never'
      ocr_dpi: number
    }
    ai_processing: {
      render_dpi: number
      max_pages: number
      tile_large_sheets: boolean
      tile_max_px: number
      send_native_pdf: boolean
      temperature: number
      max_output_tokens: number
      timeout_s: number
      max_reference_chunks: number
      max_extracted_features: number
    }
    retrieval: {
      min_score: number
      keyword_weight: number
      semantic_weight: number
    }
  }
  storage: {
    data_dir: string
    configured_data_dir: string
    report_output_dir: string
    database_file: string
    folders: Record<string, { path: string; exists: boolean; file_count: number; size_bytes: number }>
  }
}

export interface AuthUser {
  id: number
  email: string
  name: string
  picture: string
  provider: string
  role: string
  last_login_at: string | null
}

export interface AuthStatus {
  authenticated: boolean
  user: AuthUser | null
  google_configured: boolean
  google_client_id_masked: string
  has_client_secret: boolean
  redirect_uri: string
  require_login: boolean
}
