// API client for QUADE CONNECT backend
const _ENV_API_URL = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '')
const RAW_API_BASE = _ENV_API_URL
  ? (_ENV_API_URL.endsWith('/api/v1') ? _ENV_API_URL : `${_ENV_API_URL}/api/v1`)
  : ''
export const API_BASE = RAW_API_BASE || '/api/v1'

// Token management
export const tokenManager = {
  get: () => localStorage.getItem('qc_token'),
  set: (token: string) => localStorage.setItem('qc_token', token),
  clear: () => localStorage.removeItem('qc_token'),
  getUserRole: () => localStorage.getItem('qc_role'),
  setUserRole: (role: string) => localStorage.setItem('qc_role', role),
  getUserName: () => localStorage.getItem('qc_name'),
  setUserName: (name: string) => localStorage.setItem('qc_name', name),
  setRefresh: (token: string) => localStorage.setItem('qc_refresh', token),
  clearAll: () => {
    localStorage.removeItem('qc_refresh')
    localStorage.removeItem('qc_token')
    localStorage.removeItem('qc_role')
    localStorage.removeItem('qc_name')
  },
}

// Core fetch wrapper
function formatApiErrorDetail(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((item) => {
        if (typeof item === 'string') return item
        if (item && typeof item === 'object' && 'msg' in item) {
          return String((item as { msg: unknown }).msg)
        }
        return JSON.stringify(item)
      })
      .filter(Boolean)
    if (msgs.length > 0) return msgs.join('; ')
  }
  if (detail && typeof detail === 'object') {
    return JSON.stringify(detail)
  }
  return ''
}

// Silent session refresh: access tokens live 15 min, refresh tokens 7 days.
let refreshInFlight: Promise<boolean> | null = null
async function tryRefreshSession(): Promise<boolean> {
  const rt = localStorage.getItem('qc_refresh')
  const current = tokenManager.get()
  if (!rt && !current) return false
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const res = await fetch(`${API_BASE}/auth/refresh`, {
          method: 'POST',
          headers: {
            ...(rt
              ? { 'Content-Type': 'application/json' }
              : { Authorization: `Bearer ${current}` }),
          },
          ...(rt ? { body: JSON.stringify({ refresh_token: rt }) } : {}),
        })
        if (!res.ok) return false
        const data = await res.json()
        tokenManager.set(data.access_token)
        if (data.refresh_token) tokenManager.setRefresh(data.refresh_token)
        return true
      } catch {
        return false
      } finally {
        setTimeout(() => {
          refreshInFlight = null
        }, 0)
      }
    })()
  }
  return refreshInFlight
}

export async function apiFetch<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const isAuthEndpoint =
    endpoint.startsWith('/auth/login') ||
    endpoint.startsWith('/auth/register') ||
    endpoint.startsWith('/auth/verify-otp') ||
    endpoint.startsWith('/auth/resend-otp') ||
    endpoint.startsWith('/auth/send-otp') ||
    endpoint.startsWith('/auth/refresh') ||
    endpoint.startsWith('/auth/google')

  const doFetch = async (): Promise<Response> => {
    const token = tokenManager.get()
    const headers: HeadersInit = {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    }
    try {
      return await fetch(`${API_BASE}${endpoint}`, { ...options, headers })
    } catch {
      throw new Error(
        'Unable to reach backend API (http://127.0.0.1:8000). Ensure the backend server is running.'
      )
    }
  }

  let res = await doFetch()
  if (res.status === 401 && !isAuthEndpoint && (await tryRefreshSession())) {
    res = await doFetch()
  }

  if (!res.ok) {
    if (
      res.status === 401 &&
      !endpoint.startsWith('/auth/login') &&
      !endpoint.startsWith('/auth/register') &&
      !endpoint.startsWith('/auth/verify-otp') &&
      !endpoint.startsWith('/auth/resend-otp') &&
      !endpoint.startsWith('/auth/google')
    ) {
      tokenManager.clearAll()
    }

    const rawText = await res.text().catch(() => '')
    let detailMessage = ''
    if (rawText) {
      try {
        const parsed = JSON.parse(rawText) as { detail?: unknown; message?: string }
        detailMessage = formatApiErrorDetail(parsed.detail) || parsed.message || ''
      } catch {
        // Non-JSON error body
      }
    }

    if (!detailMessage && res.status >= 500) {
      throw new Error(
        'Backend API server is offline (http://127.0.0.1:8000). Start the backend server and retry.'
      )
    }

    throw new Error(detailMessage || `Request failed (HTTP ${res.status})`)
  }

  if (res.status === 204) return undefined as T
  return res.json()
}

// ─── Auth ────────────────────────────────────────────────────────────────────

export type RegistrationRole =
  | 'ADMIN'
  | 'PRODUCT_ENGINEER'
  | 'TEAM_LEAD'
  | 'ENGINEER'
  | 'QC_REVIEWER'
  | 'CLIENT'
  | 'USER'

export interface RegisterPayload {
  name: string
  email: string
  phone: string
  password: string
  role: RegistrationRole
}

export interface OTPVerifyPayload {
  email: string
  otp: string
}

export interface LoginPayload {
  identifier: string
  password: string
}

export interface ResendOTPPayload {
  email: string
}

export interface GoogleAuthPayload {
  credential?: string
  email?: string
  name?: string
  picture?: string
  role?: RegistrationRole
}

export interface UserData {
  id: string
  name: string
  email: string
  phone: string
  role: string
  is_verified?: boolean
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: UserData
  role?: string
  name?: string
  user_id?: string
}

export const authAPI = {
  register: (data: RegisterPayload) =>
    apiFetch<{ success: boolean; message: string; expires_in_seconds?: number; demo_verification_code?: string }>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  resendOTP: (data: ResendOTPPayload) =>
    apiFetch<{ success: boolean; message: string; expires_in_seconds?: number; demo_verification_code?: string }>('/auth/resend-otp', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  verifyOTP: (data: OTPVerifyPayload) =>
    apiFetch<AuthResponse>('/auth/verify-otp', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  login: (data: LoginPayload) =>
    apiFetch<AuthResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  google: (data: GoogleAuthPayload) =>
    apiFetch<AuthResponse>('/auth/google', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  me: () => apiFetch<UserData>('/auth/me'),

  refresh: () =>
    apiFetch<AuthResponse>('/auth/refresh', {
      method: 'POST',
    }),

  logout: () =>
    apiFetch<{ success: boolean; message: string }>('/auth/logout', {
      method: 'POST',
    }),
}

// ─── Workspaces ──────────────────────────────────────────────────────────────

export interface Workspace {
  id: string
  name: string
  owner_id: string
}

export const workspaceAPI = {
  list: () => apiFetch<Workspace[]>('/workspaces'),
  create: (name: string) =>
    apiFetch<Workspace>('/workspaces', {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),
}

// ─── Boards ──────────────────────────────────────────────────────────────────

export interface Board {
  id: string
  name: string
  workspace_id: string
}

export const boardAPI = {
  list: (workspaceId: string) => apiFetch<Board[]>(`/workspaces/${workspaceId}/boards`),
  create: (workspaceId: string, name: string) =>
    apiFetch<Board>('/boards', {
      method: 'POST',
      body: JSON.stringify({ workspace_id: workspaceId, name }),
    }),
}

// ─── Groups ──────────────────────────────────────────────────────────────────

export interface Group {
  id: string
  title: string
  color_hex: string
  position: number
  board_id: string
}

export const groupAPI = {
  list: (boardId: string) => apiFetch<Group[]>(`/boards/${boardId}/groups`),
  create: (boardId: string, data: { title: string; color_hex: string }) =>
    apiFetch<Group>(`/boards/${boardId}/groups`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),
}

// ─── Items ───────────────────────────────────────────────────────────────────

export interface Item {
  id: string
  name: string
  position: number
  group_id: string
  column_values?: Record<string, unknown>
}

export const itemAPI = {
  list: (groupId: string) => apiFetch<Item[]>(`/groups/${groupId}/items`),
  create: (groupId: string, name: string) =>
    apiFetch<Item>(`/groups/${groupId}/items`, {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),
  updateCell: (itemId: string, columnId: string, value: unknown) =>
    apiFetch<{ success: boolean }>(`/items/${itemId}/cells/${columnId}`, {
      method: 'PATCH',
      body: JSON.stringify({ value }),
    }),
}

// ─── Channels (Teams Chat) ──────────────────────────────────────────────────

export interface Channel {
  id: string
  workspace_id: string
  name: string
  type: 'TEAM' | 'CLIENT' | 'ITEM'
  description?: string
  created_at: string
}

export interface MessageSender {
  id: string
  name: string
  email: string
  role: string
}

export interface ChatMessage {
  id: string
  channel_id?: string
  item_id?: string
  sender_id: string
  content: string
  created_at: string
  sender?: MessageSender
}

export const channelAPI = {
  list: (workspaceId: string) =>
    apiFetch<Channel[]>(`/workspaces/${workspaceId}/channels`),
  create: (workspaceId: string, data: { name: string; type?: string; description?: string }) =>
    apiFetch<Channel>(`/workspaces/${workspaceId}/channels`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),
}

export const messageAPI = {
  listChannel: (channelId: string, limit = 50) =>
    apiFetch<ChatMessage[]>(`/channels/${channelId}/messages?limit=${limit}`),
  postChannel: (channelId: string, content: string) =>
    apiFetch<ChatMessage>(`/channels/${channelId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),
  listItemUpdates: (itemId: string) =>
    apiFetch<ChatMessage[]>(`/items/${itemId}/updates`),
  postItemUpdate: (itemId: string, content: string) =>
    apiFetch<ChatMessage>(`/items/${itemId}/updates`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),
}

// ─── Document S3 Presigned API ────────────────────────────────────────────────

export interface PresignedUploadInitPayload {
  project_id?: string
  document_id?: string
  file_name: string
  title?: string
  category?: string
  mime_type?: string
  size_bytes: number
  is_client_visible?: boolean
}

export interface PresignedUploadInitResponse {
  document_id: string
  version_id: string
  project_id: string
  version_number: number
  file_name: string
  mime_type: string
  upload_url: string
  upload_method: string
  required_headers: Record<string, string>
  expires_in_seconds: number
}

export interface DocumentVersionMeta {
  id: string
  version_number: number
  mime_type: string
  size_bytes: number
  sha256_checksum?: string | null
  upload_status: 'PENDING' | 'UPLOADED' | 'FAILED'
  uploaded_by: string
  created_at: string
  completed_at?: string | null
}

export interface DocumentMeta {
  id: string
  project_id: string
  category: string
  title: string
  file_name: string
  current_version: number
  is_client_visible: boolean
  created_by: string
  created_at: string
  updated_at: string
  latest_version?: DocumentVersionMeta | null
  versions: DocumentVersionMeta[]
}

export interface PresignedDownloadResponse {
  document_id: string
  version_id: string
  version_number: number
  file_name: string
  mime_type: string
  size_bytes: number
  download_url: string
  disposition: 'inline' | 'attachment'
  expires_in_seconds: number
}

export const documentAPI = {
  uploadInit: (payload: PresignedUploadInitPayload) =>
    apiFetch<PresignedUploadInitResponse>('/documents/upload-init', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  uploadComplete: (
    documentId: string,
    payload?: { version_id?: string; size_bytes?: number; sha256_checksum?: string }
  ) =>
    apiFetch<DocumentMeta>(`/documents/${documentId}/upload-complete`, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    }),
  listByProject: (projectId: string) =>
    apiFetch<DocumentMeta[]>(`/projects/${projectId}/documents`),
  get: (documentId: string) =>
    apiFetch<DocumentMeta>(`/documents/${documentId}`),
  getDownloadUrl: (documentId: string, disposition: 'inline' | 'attachment' = 'inline') =>
    apiFetch<PresignedDownloadResponse>(
      `/documents/${documentId}/download-url?disposition=${encodeURIComponent(disposition)}`
    ),
}

// ─── Customers & Projects API ────────────────────────────────────────────────

export interface CustomerRecord {
  id: string
  name: string
  customer_code: string
  email?: string | null
  phone?: string | null
  billing_address?: string | null
  status: string
  created_at?: string | null
}

export interface CustomerDetailRecord extends CustomerRecord {
  projects_count: number
  projects: ProjectRecord[]
}

export type ProjectStatusType =
  | 'REQUESTED'
  | 'ESTIMATING'
  | 'AWARDED'
  | 'PLANNING'
  | 'ENGINEERING'
  | 'QC'
  | 'CLIENT_REVIEW'
  | 'APPROVED'
  | 'EXECUTION'
  | 'CLOSEOUT'
  | 'ARCHIVED'

export interface ProjectRecord {
  id: string
  project_number: string
  customer_id: string
  customer_name?: string | null
  name: string
  description?: string | null
  project_type?: string | null
  site_location?: string | null
  status: ProjectStatusType
  review_status?: string
  workflow_state?: string
  priority: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
  manager_id?: string | null
  start_date?: string | null
  due_date?: string | null
  started_at?: string | null
  progress: number
  version: number
  updated_at?: string | null
  contract_value?: number | null
  budget?: number | null
  turnover?: number | null
  profit_margin?: number | null
}

export interface ProjectListResponse {
  total: number
  page: number
  page_size: number
  items: ProjectRecord[]
}

export interface ProjectCreatePayload {
  customer_id: string
  name: string
  description?: string
  project_type?: string
  site_location?: string
  priority?: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
  contract_value?: number
  budget?: number
}

export interface AuditActivityItem {
  id: string
  action: string
  actor_id?: string | null
  entity_type?: string
  entity_id?: string
  project_id?: string | null
  detail?: Record<string, unknown> | null
  created_at?: string | null
}

export const customerAPI = {
  list: () => apiFetch<CustomerRecord[]>('/customers'),
  get: (customerId: string) => apiFetch<CustomerDetailRecord>(`/customers/${customerId}`),
  create: (payload: { name: string; email?: string; phone?: string; billing_address?: string }) =>
    apiFetch<CustomerRecord>('/customers', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  update: (
    customerId: string,
    payload: { name?: string; email?: string; phone?: string; billing_address?: string; status?: string }
  ) =>
    apiFetch<CustomerRecord>(`/customers/${customerId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
}

export const projectAPI = {
  list: (params?: { status?: string; customer_id?: string; q?: string; page?: number; page_size?: number }) => {
    const sp = new URLSearchParams()
    if (params?.status) sp.set('status', params.status)
    if (params?.customer_id) sp.set('customer_id', params.customer_id)
    if (params?.q) sp.set('q', params.q)
    if (params?.page) sp.set('page', String(params.page))
    if (params?.page_size) sp.set('page_size', String(params.page_size))
    const qs = sp.toString()
    return apiFetch<ProjectListResponse>(`/projects${qs ? `?${qs}` : ''}`)
  },
  get: (projectId: string) => apiFetch<ProjectRecord>(`/projects/${projectId}`),
  create: (payload: ProjectCreatePayload) =>
    apiFetch<ProjectRecord>('/projects', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  update: (projectId: string, payload: Partial<ProjectCreatePayload> & { version: number }) =>
    apiFetch<ProjectRecord>(`/projects/${projectId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  transition: (projectId: string, to_status: ProjectStatusType, version: number) =>
    apiFetch<ProjectRecord>(`/projects/${projectId}/transition`, {
      method: 'POST',
      body: JSON.stringify({ to_status, version }),
    }),
  archive: (projectId: string, version?: number) =>
    apiFetch<ProjectRecord>(`/projects/${projectId}/archive`, {
      method: 'POST',
      body: JSON.stringify(version !== undefined ? { version } : {}),
    }),
  getActivity: (projectId: string, limit = 30) =>
    apiFetch<AuditActivityItem[]>(`/projects/${projectId}/activity?limit=${limit}`),
}

// ─── Operations, Work Orders, Drawings & Pay Plan API ───────────────────────

export interface DashboardOverviewData {
  total_projects: number
  active_projects: number
  projects_by_status: Record<string, number>
  total_customers: number
  total_documents: number
  total_work_orders: number
  total_drawings: number
  total_hours_logged: number
  total_budget_hours: number
  total_contract_value?: number
  total_budget?: number
  recent_activity: AuditActivityItem[]
}

export interface WorkOrderBreakdownItem {
  id: string
  work_order_id: string
  category: 'engineering' | 'qc' | string
  task_name: string
  assigned_engineer_id?: string | null
  assigned_engineer_name?: string | null
  assigned_qc_id?: string | null
  assigned_qc_name?: string | null
  estimated_hours: number
  actual_hours: number
  planned_date?: string | null
  completed_at?: string | null
  status: string
  comments?: string
  sequence_order: number
}

export interface EstimationSnapshotData {
  rule_version: string
  calculated_at: string
  inputs: {
    product_type: string
    classification: string
    quantity: number
    work_type: string
    is_mockup: boolean
    similar_elevation_ref?: string | null
  }
  outputs: {
    eng_estimated_hours: number
    qc_estimated_hours: number
    total_estimated_hours: number
    breakdown_count: number
  }
}

export interface WorkOrderRecord {
  id: string
  project_id: string
  project_name?: string | null
  project_number?: string | null
  code?: string
  wo_number: string
  work_order_number?: string
  title?: string
  scope: string
  description?: string | null
  sheet_id?: string | null
  status?: string
  stage: string
  eng_status?: string
  qc_status?: string
  priority?: string
  due_date?: string | null
  target_date?: string | null
  eng_planned_date?: string | null
  qc_planned_date?: string | null
  owner_id?: string | null
  rfi_ref?: string | null
  arch_plan_ref?: string | null
  arch_elevation_ref?: string | null
  mod_number?: string | null
  room_name?: string | null
  room_number?: string | null
  elevation_count?: number
  quantity?: number
  level?: string | null
  work_type?: string | null
  product_type?: string | null
  is_mockup?: boolean
  remarks?: string | null
  similar_elevation_ref?: string | null
  assigned_engineer_id?: string | null
  engineer_id?: string | null
  engineer_name?: string | null
  engineer_email?: string | null
  assigned_2d_engineer_id?: string | null
  assigned_2d_engineer_name?: string | null
  assigned_qc_id?: string | null
  qc_id?: string | null
  qc_name?: string | null
  qc_email?: string | null
  estimated_hours?: number
  eng_estimated_hours?: number
  qc_estimated_hours?: number
  estimated_engineer_hours?: number
  estimated_qc_hours?: number
  eng_actual_hours?: number
  qc_actual_hours?: number
  budget_hours: number
  actual_hours: number
  assigned_lead?: string | null
  drawing_ref?: string | null
  drawing_document_id?: string | null
  drawing_file_name?: string | null
  drawing_mime_type?: string | null
  drawing_size_bytes?: number | null
  drawing_uploaded_at?: string | null
  s3_key?: string | null
  work_order_document_id?: string | null
  qc_notes?: string | null
  estimation_snapshot?: EstimationSnapshotData | null
  breakdowns?: WorkOrderBreakdownItem[]
  engineering_breakdowns?: WorkOrderBreakdownItem[]
  qc_breakdowns?: WorkOrderBreakdownItem[]
  kanban_column?: string
  total_tasks?: number
  completed_tasks?: number
  progress_percent?: number
  created_at?: string | null
  updated_at?: string | null
}

export interface ManualWorkOrderCreatePayload {
  code?: string
  room_name: string
  room_number?: string
  mod_number?: string
  rfi_ref?: string
  arch_plan_ref?: string
  arch_elevation_ref?: string
  similar_elevation_ref?: string
  elevation_count: number
  quantity?: number
  level?: string
  work_type: string
  product_type: string
  is_mockup?: boolean
  remarks?: string
  priority?: string
  sheet_id?: string
  assigned_engineer_id?: string | null
  assigned_2d_engineer_id?: string | null
  assigned_qc_id?: string | null
  engineer_id?: string | null
  qc_id?: string | null
  eng_planned_date?: string
  qc_planned_date?: string
  eng_estimated_hours?: number
  qc_estimated_hours?: number
  estimated_engineer_hours?: number
  estimated_qc_hours?: number
  due_date?: string
  description?: string
}

export interface ExcelPreviewRow {
  row_number: number
  room_name: string
  elevation_count: number
  level: string
  work_type: string
  product_type: string
  engineer_id?: string | null
  engineer_name?: string | null
  qc_id?: string | null
  qc_name?: string | null
  estimated_engineer_hours: number
  estimated_qc_hours: number
  errors: string[]
  valid: boolean
}

export interface ExcelPreviewResponse {
  file_name: string
  total_rows: number
  valid_rows: number
  invalid_rows: number
  rows: ExcelPreviewRow[]
}

export interface EngineerWorkOrdersKanbanResponse {
  'To Do': WorkOrderRecord[]
  'In Progress': WorkOrderRecord[]
  'Ready for QC': WorkOrderRecord[]
  Rejected: WorkOrderRecord[]
  'QC Approved'?: WorkOrderRecord[]
  items: WorkOrderRecord[]
  total: number
}

export interface ActiveTimerSession {
  id: string
  project_id: string
  work_order_id: string
  breakdown_id?: string | null
  wo_number?: string | null
  room_name?: string | null
  user_id: string
  is_running: boolean
  started_at?: string | null
  ended_at?: string | null
  hours: number
  elapsed_seconds: number
  notes: string
}

export interface WorkOrderDrawingDocument {
  id: string
  work_order_id: string
  file_name: string
  s3_key: string
  file_size: number
  mime_type: string
  uploaded_by?: string | null
  uploaded_by_name?: string | null
  version_label?: string
  created_at?: string | null
  view_url: string
  presigned_url: string
}

export interface ProjectWorkspaceFileItem {
  id: string
  project_id: string
  folder_type: 'input' | 'project_files' | string
  sheet_id?: string | null
  file_name: string
  s3_key: string
  uploaded_by?: string | null
  uploaded_by_name?: string | null
  created_at?: string | null
  revision_number?: number
  revision_label?: string
  is_latest?: boolean
  view_url: string
  download_url: string
}

export interface ProjectWorkspaceFilesResponse {
  input: ProjectWorkspaceFileItem[]
  project_files?: Record<string, ProjectWorkspaceFileItem[]>
}

export interface ProjectNoteResponse {
  id?: string
  project_id: string
  content: string
  updated_by?: string | null
  updated_by_name?: string | null
  updated_at?: string | null
}

export interface TaskRecord {
  id: string
  work_order_id: string
  project_id: string
  title: string
  description?: string | null
  status: 'Todo' | 'In Progress' | 'Done' | string
  assigned_user_id?: string | null
  assigned_user_name?: string | null
  assigned_user_email?: string | null
  due_date?: string | null
  estimated_hours: number
  notes?: string | null
  completed_at?: string | null
  created_by?: string | null
  created_at?: string | null
  updated_at?: string | null
  project_name?: string | null
  project_number?: string | null
  work_order_title?: string | null
  work_order_number?: string | null
}

export interface EngineerMyTasksResponse {
  Todo: TaskRecord[]
  'In Progress': TaskRecord[]
  Done: TaskRecord[]
  tasks: TaskRecord[]
  total: number
}

export interface DrawingRevisionRecord {
  id: string
  revision_code: string
  document_id?: string | null
  notes?: string | null
  status: string
  created_at?: string | null
}

export interface DrawingRecord {
  id: string
  project_id: string
  work_order_id?: string | null
  wo_number?: string | null
  drawing_number: string
  title: string
  version_set: string
  tags?: string | null
  elevation_title?: string | null
  modules_desc?: string | null
  status: string
  current_revision: string
  created_at?: string | null
  updated_at?: string | null
  revisions: DrawingRevisionRecord[]
}

export interface PayPlanRateRow {
  id: string
  role_name: string
  hourly_rate: number
  budget_hours: number
  planned_labor: number
  currency: string
  effective_from?: string | null
}

export interface PayPlanReport {
  rates: PayPlanRateRow[]
  total_budget_hours: number
  total_planned_labor: number
}

export interface BoxConnectionStatus {
  provider: string
  account_label: string
  connected: boolean
  oauth_configured: boolean
  client_id?: string | null
  redirect_uri: string
  has_refresh_token: boolean
  expires_at?: string | null
  expires_in_seconds: number
  needs_refresh: boolean
  last_refreshed_at?: string | null
  external_user_email?: string | null
  external_user_name?: string | null
  message: string
}

export const operationsAPI = {
  getOverview: () => apiFetch<DashboardOverviewData>('/dashboard/overview'),
  listWorkOrders: (projectId: string) =>
    apiFetch<WorkOrderRecord[]>(`/projects/${projectId}/work-orders`),
  createWorkOrder: (
    projectId: string,
    payload: {
      wo_number?: string
      scope: string
      stage?: string
      budget_hours?: number
      assigned_lead?: string
      drawing_ref?: string
    }
  ) =>
    apiFetch<WorkOrderRecord>(`/projects/${projectId}/work-orders`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listDrawings: (projectId: string) =>
    apiFetch<DrawingRecord[]>(`/projects/${projectId}/drawings`),
  createDrawing: (
    projectId: string,
    payload: {
      drawing_number: string
      title: string
      version_set?: string
      tags?: string
      elevation_title?: string
      modules_desc?: string
    }
  ) =>
    apiFetch<DrawingRecord>(`/projects/${projectId}/drawings`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateDrawing: (
    drawingId: string,
    payload: {
      drawing_number?: string
      title?: string
      version_set?: string
      tags?: string
      status?: string
    }
  ) =>
    apiFetch<DrawingRecord>(`/drawings/${drawingId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  getPayPlan: () => apiFetch<PayPlanReport>('/reports/pay-plan'),
}

export const boxOAuthAPI = {
  getStatus: () => apiFetch<BoxConnectionStatus>('/box/status'),
  getAuthUrl: (redirectUri?: string) =>
    apiFetch<{ authorize_url: string; state: string; redirect_uri: string }>(
      `/box/auth-url${redirectUri ? `?redirect_uri=${encodeURIComponent(redirectUri)}` : ''}`
    ),
  callback: (code: string, state: string, redirectUri?: string) =>
    apiFetch<BoxConnectionStatus>('/box/callback', {
      method: 'POST',
      body: JSON.stringify({ code, state, redirect_uri: redirectUri }),
    }),
  refresh: () =>
    apiFetch<BoxConnectionStatus>('/box/refresh', {
      method: 'POST',
      body: JSON.stringify({}),
    }),
  disconnect: () =>
    apiFetch<{ connected: boolean; disconnected: boolean }>('/box/disconnect', {
      method: 'DELETE',
    }),
}

// ─── WebSocket Helper ────────────────────────────────────────────────────────

const getWsBase = () => {
  if (RAW_API_BASE.startsWith('https://')) return RAW_API_BASE.replace(/^https:\/\//, 'wss://')
  if (RAW_API_BASE.startsWith('http://')) return RAW_API_BASE.replace(/^http:\/\//, 'ws://')
  if (typeof window === 'undefined') return 'ws://localhost:8000/api/v1'
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}/api/v1`
}

export function createChatWebSocket(
  roomId: string,
  onMessage: (data: any) => void,
  onClose?: () => void
): WebSocket {
  const ws = new WebSocket(`${getWsBase()}/ws/${roomId}`)
  ws.onmessage = (ev) => {
    try {
      const data = JSON.parse(ev.data)
      onMessage(data)
    } catch (e) {
      console.error('[WS] Parse error:', e)
    }
  }
  ws.onclose = () => onClose?.()
  ws.onerror = (e) => console.error('[WS] Error:', e)
  return ws
}

export function sendWsMessage(ws: WebSocket, content: string) {
  const token = tokenManager.get()
  ws.send(JSON.stringify({ token, content }))
}

// ─── Stage 2: Review Workflow, Team Assignment, State Machine & Notifications ─

export interface ReviewQueueProject {
  id: string
  project_number: string
  customer_id: string
  customer_name?: string | null
  client_name?: string | null
  client_email?: string | null
  name: string
  description?: string | null
  project_type?: string | null
  site_location?: string | null
  status: string
  priority: string
  review_status: string
  workflow_state?: string
  reviewed_by?: string | null
  reviewed_at?: string | null
  rejection_reason?: string | null
  info_request_notes?: string | null
  submitted_at?: string | null
  approved_at?: string | null
  started_at?: string | null
  version: number
  created_by?: string | null
  created_at?: string | null
  documents?: ReviewDetailDocument[]
}

export interface ReviewDetailDocument {
  id: string
  project_id: string
  category: string
  title: string
  file_name: string
  current_version: number
  is_client_visible: boolean
  upload_status?: string | null
  size_bytes: number
  mime_type?: string | null
  created_at?: string | null
}

export interface ProjectReviewEntry {
  id: string
  project_id: string
  reviewer_id?: string | null
  action: string
  notes?: string | null
  created_at?: string | null
}

export interface ProjectReviewDetail {
  project: ReviewQueueProject
  documents: ReviewDetailDocument[]
  reviews: ProjectReviewEntry[]
}

export interface AssignableUser {
  id: string
  name: string
  email: string
  role: string
  role_enum?: string
}

export interface AssignMembersPayload {
  pm_id: string
  engineer_ids: string[]
  qc_ids: string[]
  field_ids?: string[]
}

export interface AdminEmployeeRecord {
  id: string
  name: string
  email: string
  phone?: string | null
  role: string
  role_enum?: string
  organization_id?: string | null
  is_active: boolean
  is_verified?: boolean
  created_at?: string | null
}

export interface CreateEmployeePayload {
  name: string
  email: string
  password: string
  role: string
  phone?: string
}

export interface TeamMemberRecord {
  user_id: string
  name?: string | null
  email?: string | null
  role?: string | null
  project_role: string
  is_active: boolean
  assigned_at?: string | null
  assigned_by?: string | null
}

export interface NotificationItem {
  id: string
  type: string
  title: string
  message?: string | null
  entity_type?: string | null
  entity_id?: string | null
  action_url?: string | null
  is_read: boolean
  created_at?: string | null
}

export const reviewWorkflowAPI = {
  listPending: () => apiFetch<ReviewQueueProject[]>('/admin/projects/pending'),
  getReview: (projectId: string) =>
    apiFetch<ProjectReviewDetail>(`/admin/projects/${projectId}/review`),
  approve: (projectId: string, notes?: string) =>
    apiFetch<{
      status: string
      project_id: string
      review_status: string
      workflow_state?: string
      project_status: string
    }>(`/admin/projects/${projectId}/approve`, {
      method: 'POST',
      body: JSON.stringify({ notes: notes || null }),
    }),
  reject: (projectId: string, reason: string) =>
    apiFetch<{
      status: string
      project_id: string
      review_status: string
      workflow_state?: string
    }>(`/admin/projects/${projectId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  requestInfo: (projectId: string, notes: string) =>
    apiFetch<{
      status: string
      project_id: string
      review_status: string
      workflow_state?: string
    }>(`/admin/projects/${projectId}/request-info`, {
      method: 'POST',
      body: JSON.stringify({ notes }),
    }),
  listAssignableUsers: (q?: string) =>
    apiFetch<AssignableUser[]>(
      `/admin/assignable-users${q ? `?q=${encodeURIComponent(q)}` : ''}`
    ),
  getAvailableMembers: (projectId: string) =>
    apiFetch<AssignableUser[]>(`/admin/projects/${projectId}/available-members`),
  assignMembers: (projectId: string, payload: AssignMembersPayload) =>
    apiFetch<{
      status: string
      assigned_count: number
      project_id: string
      workflow_state: string
      project_status: string
    }>(`/admin/projects/${projectId}/assign-members`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getTeam: (projectId: string) =>
    apiFetch<{
      project_id: string
      workflow_state: string
      manager_id?: string | null
      members: TeamMemberRecord[]
    }>(`/admin/projects/${projectId}/team`),
  assignTeam: (
    projectId: string,
    payload: {
      members: { user_id: string; project_role: string }[]
      manager_id?: string | null
    }
  ) =>
    apiFetch<{
      status: string
      project_id: string
      workflow_state: string
      members: TeamMemberRecord[]
    }>(`/admin/projects/${projectId}/assign-team`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  removeMember: (projectId: string, userId: string) =>
    apiFetch<{
      status: string
      project_id: string
      members: TeamMemberRecord[]
    }>(`/admin/projects/${projectId}/members/${userId}`, {
      method: 'DELETE',
    }),
  startBuild: (projectId: string) =>
    apiFetch<{
      status: string
      project_id: string
      workflow_state: string
      project_status: string
      started_at?: string | null
    }>(`/admin/projects/${projectId}/start-build`, {
      method: 'POST',
    }),
  runWorkflowEvent: (projectId: string, event: string, notes?: string) =>
    apiFetch<{
      status: string
      project_id: string
      event: string
      from: string
      workflow_state: string
      project_status: string
    }>(`/projects/${projectId}/workflow/${event}`, {
      method: 'POST',
      body: JSON.stringify({ notes: notes || null }),
    }),
  resubmitClientProject: (projectId: string, notes?: string) =>
    apiFetch<{
      status: string
      project_id: string
      review_status: string
      workflow_state: string
    }>(`/client/projects/${projectId}/resubmit`, {
      method: 'POST',
      body: JSON.stringify({ notes: notes || null }),
    }),
}

export const notificationAPI = {
  list: (unreadOnly = false) =>
    apiFetch<NotificationItem[]>(
      `/notifications${unreadOnly ? '?unread_only=true' : ''}`
    ),
  unreadCount: () => apiFetch<{ unread: number }>('/notifications/unread-count'),
  markRead: (notificationId: string) =>
    apiFetch<NotificationItem>(`/notifications/${notificationId}/read`, {
      method: 'POST',
    }),
  markAllRead: () =>
    apiFetch<{ updated: number }>('/notifications/read-all', {
      method: 'POST',
    }),
}

export const adminUsersAPI = {
  list: () => apiFetch<AdminEmployeeRecord[]>('/admin/users'),
  create: (payload: CreateEmployeePayload) =>
    apiFetch<AdminEmployeeRecord>('/admin/users', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateStatus: (userId: string, is_active: boolean) =>
    apiFetch<AdminEmployeeRecord>(`/admin/users/${userId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ is_active }),
    }),
}

export const workOrderAPI = {
  list: (projectId: string) =>
    apiFetch<WorkOrderRecord[]>(`/projects/${projectId}/work-orders`),
  getHourRates: () =>
    apiFetch<{ work_type_rates: Record<string, number>; qc_hours_ratio: number }>(
      '/work-orders/hour-rates'
    ),
  previewEstimate: (params: {
    product_type: string
    quantity: number
    work_type: string
    is_mockup: boolean
    similar_elevation_ref?: string
  }) => {
    const sp = new URLSearchParams({
      product_type: params.product_type,
      quantity: String(params.quantity || 1),
      work_type: params.work_type,
      is_mockup: String(Boolean(params.is_mockup)),
    })
    if (params.similar_elevation_ref) {
      sp.set('similar_elevation_ref', params.similar_elevation_ref)
    }
    return apiFetch<{
      eng_estimated_hours: number
      qc_estimated_hours: number
      total_estimated_hours: number
      breakdowns: Array<{
        sequence_order: number
        category: string
        task_name: string
        estimated_hours: number
      }>
      snapshot: EstimationSnapshotData
    }>(`/work-orders/estimate-preview?${sp.toString()}`)
  },
  listBreakdowns: (workOrderId: string) =>
    apiFetch<WorkOrderBreakdownItem[]>(`/work-orders/${workOrderId}/breakdowns`),
  updateBreakdown: (
    breakdownId: string,
    payload: {
      status?: string
      assigned_engineer_id?: string | null
      assigned_qc_id?: string | null
      comments?: string
      estimated_hours?: number
    }
  ) =>
    apiFetch<WorkOrderBreakdownItem>(`/breakdowns/${breakdownId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  startBreakdownTimer: (breakdownId: string) =>
    apiFetch<{
      id: string
      work_order_id: string
      breakdown_id: string
      task_name: string
      category: string
      start_time: string
      is_running: boolean
    }>(`/breakdowns/${breakdownId}/timer/start`, {
      method: 'POST',
    }),
  stopBreakdownTimer: (breakdownId: string) =>
    apiFetch<{
      stopped_timer_id: string
      breakdown_id: string
      task_name: string
      duration_minutes: number
      breakdown_actual_hours: number
      eng_actual_hours: number
      qc_actual_hours: number
      work_order_actual_hours: number
      work_order: WorkOrderRecord
    }>(`/breakdowns/${breakdownId}/timer/stop`, {
      method: 'POST',
    }),
  submitBreakdownQcDecision: (
    breakdownId: string,
    decision: 'Approved' | 'Rejected',
    comments?: string
  ) =>
    apiFetch<WorkOrderRecord>(`/breakdowns/${breakdownId}/qc-decision`, {
      method: 'POST',
      body: JSON.stringify({ decision, comments }),
    }),
  create: (
    projectId: string,
    payload: {
      title: string
      description?: string
      due_date?: string
      owner_id?: string
    }
  ) =>
    apiFetch<WorkOrderRecord>(`/projects/${projectId}/work-orders`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  createManual: (projectId: string, payload: ManualWorkOrderCreatePayload) =>
    apiFetch<WorkOrderRecord>(`/projects/${projectId}/work-orders/manual`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  previewExcelImport: async (projectId: string, file: File): Promise<ExcelPreviewResponse> => {
    const token = tokenManager.get()
    const form = new FormData()
    form.append('file', file)
    const res = await fetch(`${API_BASE}/projects/${projectId}/work-orders/import-preview`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      throw new Error(err.detail || `Failed to preview import (HTTP ${res.status})`)
    }
    return res.json()
  },
  confirmBulkImport: (projectId: string, items: ManualWorkOrderCreatePayload[]) =>
    apiFetch<{ status: string; created_count: number; items: WorkOrderRecord[] }>(
      `/projects/${projectId}/work-orders/bulk-confirm`,
      {
        method: 'POST',
        body: JSON.stringify({ items }),
      }
    ),
  getTemplateDownloadUrl: () => `${API_BASE}/work-orders/template`,
  getXlsxTemplateUrl: () => `${API_BASE}/work-orders/template`,
  exportExcel: async (projectId: string, projectNumber?: string): Promise<void> => {
    const token = tokenManager.get()
    const res = await fetch(`${API_BASE}/projects/${projectId}/work-orders/export`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      throw new Error(err.detail || `Excel export failed (HTTP ${res.status})`)
    }
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `quade_work_orders_${(projectNumber || projectId.slice(0, 8)).replace(/\s+/g, '_')}.xlsx`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  },
  importExcelDirect: async (
    projectId: string,
    file: File
  ): Promise<{ status: string; file_name: string; created_count: number; warnings?: string[]; items: WorkOrderRecord[] }> => {
    const token = tokenManager.get()
    const form = new FormData()
    form.append('file', file)
    const res = await fetch(`${API_BASE}/projects/${projectId}/work-orders/import`, {
      method: 'POST',
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        'X-File-Name': file.name,
      },
      body: form,
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      throw new Error(err.detail || `Excel import failed (HTTP ${res.status})`)
    }
    return res.json()
  },
  update: (
    workOrderId: string,
    payload: {
      title?: string
      description?: string
      status?: string
      due_date?: string
      room_name?: string
      elevation_count?: number
      level?: string
      work_type?: string
      product_type?: string
      engineer_id?: string | null
      qc_id?: string | null
      estimated_engineer_hours?: number
      estimated_qc_hours?: number
    }
  ) =>
    apiFetch<WorkOrderRecord>(`/work-orders/${workOrderId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
}

export const engineerWorkOrderAPI = {
  myWorkOrders: () =>
    apiFetch<EngineerWorkOrdersKanbanResponse>('/engineer/my-work-orders'),
  listDrawings: (workOrderId: string) =>
    apiFetch<WorkOrderDrawingDocument[]>(`/engineer/work-orders/${workOrderId}/drawings`),
  updateStatus: (workOrderId: string, status: string, notes?: string) =>
    apiFetch<WorkOrderRecord>(`/engineer/work-orders/${workOrderId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status, notes }),
    }),
  uploadDrawing: async (workOrderId: string, file: File): Promise<WorkOrderRecord> => {
    const token = tokenManager.get()
    const form = new FormData()
    form.append('file', file)
    const res = await fetch(`${API_BASE}/engineer/work-orders/${workOrderId}/upload-drawing`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      throw new Error(err.detail || `Drawing upload failed (HTTP ${res.status})`)
    }
    return res.json()
  },
  fetchDrawingBlobUrl: async (
    workOrderId: string,
    docId?: string
  ): Promise<{ blobUrl: string; mimeType: string; arrayBuffer: ArrayBuffer }> => {
    const token = tokenManager.get()
    const qs = docId
      ? `?doc_id=${encodeURIComponent(docId)}&disposition=inline`
      : '?disposition=inline'
    const res = await fetch(`${API_BASE}/work-orders/${workOrderId}/drawing-file${qs}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) {
      throw new Error('Could not load drawing file.')
    }
    const arrayBuffer = await res.arrayBuffer()
    const mimeType = res.headers.get('Content-Type') || 'application/pdf'
    const blob = new Blob([arrayBuffer], { type: mimeType })
    return {
      blobUrl: URL.createObjectURL(blob),
      mimeType,
      arrayBuffer,
    }
  },
  getActiveTimer: () =>
    apiFetch<{ active: ActiveTimerSession | null }>('/engineer/timer/active'),
  startTimer: (workOrderId: string, notes?: string) =>
    apiFetch<{ active: ActiveTimerSession }>('/engineer/timer/start', {
      method: 'POST',
      body: JSON.stringify({ work_order_id: workOrderId, notes }),
    }),
  stopTimer: (notes?: string) =>
    apiFetch<{ stopped: ActiveTimerSession; work_order_actual_hours: number }>(
      '/engineer/timer/stop',
      {
        method: 'POST',
        body: JSON.stringify({ notes }),
      }
    ),
}

export interface QCChecklistSavedResponse {
  id?: string
  checklist_item_id: string
  status: 'Pass' | 'Fail' | 'N/A'
  notes?: string
  reviewed_by?: string | null
  created_at?: string | null
}

export interface QCChecklistItemRecord {
  id: string
  category_id: string
  item_text: string
  display_order: number
  saved_response?: QCChecklistSavedResponse | null
}

export interface QCChecklistCategoryRecord {
  id: string
  name: string
  display_order: number
  items: QCChecklistItemRecord[]
}

export interface QCChecklistResponse {
  categories: QCChecklistCategoryRecord[]
  total_categories: number
  total_items: number
  responses: QCChecklistSavedResponse[]
}

export const qcReviewAPI = {
  listPendingReviews: () => apiFetch<WorkOrderRecord[]>('/qc/pending-reviews'),
  getChecklist: (workOrderId?: string) =>
    apiFetch<QCChecklistResponse>(
      `/qc/checklist${workOrderId ? `?work_order_id=${encodeURIComponent(workOrderId)}` : ''}`
    ),
  submit101Review: (
    workOrderId: string,
    payload: {
      responses: Array<{ checklist_item_id: string; status: 'Pass' | 'Fail' | 'N/A'; notes?: string }>
      overall_status: 'Approved' | 'Rejected'
      general_notes?: string
      training_course_id?: string | null
    }
  ) =>
    apiFetch<{
      status: string
      overall_status: string
      saved_responses_count: number
      failed_count: number
      work_order: WorkOrderRecord
    }>(`/qc/work-orders/${workOrderId}/submit-review`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  approve: (workOrderId: string, notes?: string) =>
    apiFetch<WorkOrderRecord>(`/qc/work-orders/${workOrderId}/approve`, {
      method: 'POST',
      body: JSON.stringify({ notes, checklist_passed: true }),
    }),
  reject: (
    workOrderId: string,
    reason: string,
    sheetId?: string,
    trainingCourseId?: string | null
  ) =>
    apiFetch<WorkOrderRecord>(`/qc/work-orders/${workOrderId}/reject`, {
      method: 'POST',
      body: JSON.stringify({
        reason,
        notes: reason,
        sheet_id: sheetId,
        checklist_passed: false,
        training_course_id: trainingCourseId || null,
      }),
    }),
}

export const projectWorkspaceAPI = {
  listFiles: (projectId: string) =>
    apiFetch<ProjectWorkspaceFilesResponse>(`/projects/${projectId}/files`),
  uploadFile: async (
    projectId: string,
    file: File,
    sheetId?: string
  ): Promise<ProjectWorkspaceFileItem> => {
    const token = tokenManager.get()
    const form = new FormData()
    form.append('file', file)
    if (sheetId) {
      form.append('sheet_id', sheetId)
    }
    const qs = sheetId ? `?sheet_id=${encodeURIComponent(sheetId)}` : ''
    const res = await fetch(`${API_BASE}/projects/${projectId}/files/upload${qs}`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      throw new Error(err.detail || `Upload failed (HTTP ${res.status})`)
    }
    return res.json()
  },
  fetchFileBlob: async (
    viewUrl: string
  ): Promise<{ blobUrl: string; mimeType: string; arrayBuffer: ArrayBuffer }> => {
    const token = tokenManager.get()
    const res = await fetch(viewUrl, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) {
      throw new Error('Could not load file preview.')
    }
    const arrayBuffer = await res.arrayBuffer()
    const mimeType = res.headers.get('Content-Type') || 'application/pdf'
    const blob = new Blob([arrayBuffer], { type: mimeType })
    return {
      blobUrl: URL.createObjectURL(blob),
      mimeType,
      arrayBuffer,
    }
  },
  startWorkOrderTimer: (workOrderId: string) =>
    apiFetch<{
      id: string
      work_order_id: string
      start_time: string
      end_time: string | null
      duration_minutes: number | null
      is_running: boolean
    }>(`/work-orders/${workOrderId}/timer/start`, {
      method: 'POST',
    }),
  stopWorkOrderTimer: (workOrderId: string) =>
    apiFetch<{
      id: string
      work_order_id: string
      start_time: string
      end_time: string
      duration_minutes: number
      actual_hours: number
      is_running: boolean
    }>(`/work-orders/${workOrderId}/timer/stop`, {
      method: 'POST',
    }),
  getNotes: (projectId: string) =>
    apiFetch<ProjectNoteResponse>(`/projects/${projectId}/notes`),
  saveNotes: (projectId: string, content: string) =>
    apiFetch<ProjectNoteResponse>(`/projects/${projectId}/notes`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),
  moveFile: (
    projectId: string,
    docId: string,
    payload: { target_folder_type: 'input' | 'project_files'; target_sheet_id?: string; folder_id?: string }
  ) =>
    apiFetch<ProjectWorkspaceFileItem>(`/projects/${projectId}/files/${docId}/move`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  listStickyNotes: (projectId: string) =>
    apiFetch<{ project_id: string; notes: StickyNoteItem[] }>(`/projects/${projectId}/sticky-notes`),
  createStickyNote: (projectId: string, content: string, color: 'yellow' | 'pink' | 'blue' = 'yellow') =>
    apiFetch<StickyNoteItem>(`/projects/${projectId}/sticky-notes`, {
      method: 'POST',
      body: JSON.stringify({ content, color }),
    }),
  deleteStickyNote: (projectId: string, stickyId: string) =>
    apiFetch<{ status: string; id: string }>(`/projects/${projectId}/sticky-notes/${stickyId}`, {
      method: 'DELETE',
    }),
  submitToClient: (
    projectId: string,
    payload: { diagram_doc_ids?: string[]; notes?: string; force?: boolean }
  ) =>
    apiFetch<{
      success: boolean
      project_id: string
      workflow_state: string
      approved_work_orders: number
      total_work_orders: number
      published_count: number
      published_diagrams: string[]
      message: string
    }>(`/projects/${projectId}/submit-to-client`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
}

export interface StickyNoteItem {
  id: string
  content: string
  color: 'yellow' | 'pink' | 'blue' | string
  author_id?: string | null
  author_name: string
  created_at: string
}

export const taskAPI = {
  listByWorkOrder: (workOrderId: string) =>
    apiFetch<TaskRecord[]>(`/work-orders/${workOrderId}/tasks`),
  create: (
    workOrderId: string,
    payload: {
      title: string
      description?: string
      assigned_user_id: string
      due_date?: string
      estimated_hours?: number
    }
  ) =>
    apiFetch<TaskRecord>(`/work-orders/${workOrderId}/tasks`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  update: (
    taskId: string,
    payload: {
      status?: string
      notes?: string
      title?: string
      description?: string
      assigned_user_id?: string
      due_date?: string
      estimated_hours?: number
    }
  ) =>
    apiFetch<TaskRecord>(`/tasks/${taskId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  myTasks: () => apiFetch<EngineerMyTasksResponse>('/engineer/my-tasks'),
}

export interface EmployeeRejectedTask {
  work_order_id: string
  project_id: string
  project_name?: string | null
  code: string
  room_name?: string | null
  reason: string
  training_course_id?: string | null
  training_course_title?: string | null
  training_progress?: number | null
}

export interface LearningCourseRecord {
  id: string
  title: string
  description?: string | null
  video_url: string
  category: string
  duration_minutes: number
  thumbnail_label?: string | null
  enrollment_id?: string | null
  status: string
  progress: number
  assigned_work_order_id?: string | null
  assigned_work_order_code?: string | null
}

export interface AICitationItem {
  chunk_id: string
  document_id: string
  title: string
  source_type: string
  version: string
  source_location: string
  snippet: string
  dense_score: number
  sparse_score: number
  score: number
}

export interface AskQuadeAIResponseRecord {
  log_id?: string
  answer: string
  model: string
  embedding_model?: string
  is_technical?: boolean
  intent_mode?: 'friendly_chat' | 'technical_rag'
  context_work_order_code?: string | null
  context_summary?: string | null
  citations?: AICitationItem[]
  uncertainty_flagged?: boolean
  latency_ms?: number
}

export interface RegisteredAIModelSpec {
  model_id: string
  role: string
  category: string
  revision: string
  license: string
  vram_requirement: string
  status: string
  hf_cli_auth?: string
  repo_url?: string
  pipeline_snippet: string
  direct_model_snippet: string
}

export interface AIKnowledgeDocumentRecord {
  id: string
  title: string
  source_type: string
  version: string
  project_id?: string | null
  allowed_roles: string
  chunk_count: number
  embedding_model: string
  updated_at?: string | null
}

export interface AIDrawingInspectionRecord {
  id: string
  work_order_id: string
  work_order_code?: string | null
  drawing_document_id?: string | null
  model_id: string
  sheet_title_detected?: string | null
  dimensions_extracted: Array<{
    label: string
    value: string
    confidence: string
    source: string
  }>
  materials_detected: Array<{
    tag: string
    description: string
  }>
  missing_annotations: string[]
  qc_101_precheck: Array<{
    category: string
    suggested_status: string
    note: string
  }>
  readiness_score: number
  is_preliminary: boolean
  engineer_verified: boolean
  verified_by?: string | null
  disclaimer: string
  created_at?: string | null
}

export interface AIMonitoringDashboardResponse {
  gateway_status: string
  models: RegisteredAIModelSpec[]
  metrics: {
    total_requests: number
    avg_latency_ms: number
    total_tokens: number
    estimated_cost_usd: number
    retrieval_relevance_pct: number
    citation_accuracy_pct: number
    positive_feedback_pct: number
    unanswered_or_uncertain_count: number
    escalation_count: number
    drawing_precheck_precision_pct: number
    drawing_precheck_recall_pct: number
    false_positive_rate_pct: number
    false_negative_rate_pct: number
    indexed_documents: number
    indexed_bge_m3_chunks: number
    drawing_inspections_run: number
  }
  benchmark_dataset: {
    name: string
    golden_qa_pairs: number
    annotated_shop_drawing_sheets: number
    status: string
  }
  recent_logs: Array<{
    id: string
    user_role: string
    request_category: string
    model_id: string
    prompt_summary: string
    latency_ms: number
    tokens: number
    estimated_cost_usd: number
    uncertainty_flagged: boolean
    escalated_to_question_id?: string | null
    feedback_rating?: number | null
    created_at?: string | null
  }>
}

export interface EmployeeDashboardResponse {
  total_assigned_tasks: number
  pending_qc: number
  open_questions: number
  kpi: {
    total_assigned_tasks: number
    total_tasks_today: number
    pending_qc: number
    open_questions: number
  }
  rejected_tasks: EmployeeRejectedTask[]
}

export interface EmployeeMyDayTask {
  id: string
  work_order_id: string
  project_id: string
  work_order_code: string
  room_name?: string | null
  task_name: string
  category: string
  estimated_hours: number
  actual_hours: number
  planned_date?: string | null
  status: string
  is_overdue: boolean
  is_timer_running: boolean
}

export interface EmployeeQuestionMessage {
  id: string
  question_id: string
  user_id: string
  user_name?: string | null
  user_role?: string | null
  message: string
  attachment_url?: string | null
  created_at: string
}

export interface EmployeeQuestionRecord {
  id: string
  user_id: string
  user_name?: string | null
  project_id?: string | null
  project_name?: string | null
  work_order_id?: string | null
  work_order_code?: string | null
  title: string
  description?: string | null
  status: string
  is_blocking: boolean
  created_at: string
  messages: EmployeeQuestionMessage[]
}

export const employeeAPI = {
  getDashboard: () => apiFetch<EmployeeDashboardResponse>('/employee/dashboard'),
  getMyDay: () => apiFetch<EmployeeMyDayTask[]>('/employee/my-day'),
  getMyQuestions: () => apiFetch<EmployeeQuestionRecord[]>('/employee/questions'),
  createQuestion: (payload: {
    title: string
    description?: string
    project_id?: string | null
    work_order_id?: string | null
    is_blocking: boolean
  }) =>
    apiFetch<EmployeeQuestionRecord>('/employee/questions', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  replyQuestion: (questionId: string, payload: { message: string; attachment_url?: string }) =>
    apiFetch<EmployeeQuestionRecord>(`/employee/questions/${questionId}/reply`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  askAi: (payload: {
    question: string
    project_id?: string | null
    work_order_id?: string | null
    history?: Array<{ role: 'user' | 'assistant'; content: string }>
  }) =>
    apiFetch<AskQuadeAIResponseRecord>('/employee/ask-ai', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listCourses: () => apiFetch<LearningCourseRecord[]>('/employee/learning/courses'),
  updateCourseProgress: (courseId: string, progress: number) =>
    apiFetch<LearningCourseRecord>(`/employee/learning/courses/${courseId}/progress`, {
      method: 'POST',
      body: JSON.stringify({ progress }),
    }),
  assignTrainingCourse: (payload: {
    engineer_id: string
    course_id: string
    work_order_id?: string | null
  }) =>
    apiFetch<LearningCourseRecord>('/employee/learning/assign', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
}

export const aiPlatformAPI = {
  listModels: () =>
    apiFetch<{
      gateway_version: string
      credentials_exposed_to_frontend: boolean
      models: RegisteredAIModelSpec[]
    }>('/ai/models'),
  listKnowledge: () => apiFetch<AIKnowledgeDocumentRecord[]>('/ai/knowledge'),
  ingestKnowledge: (payload: {
    title: string
    source_type: string
    content: string
    version?: string
    project_id?: string | null
  }) =>
    apiFetch<{
      id: string
      title: string
      source_type: string
      version: string
      chunk_count: number
      embedding_model: string
      status: string
    }>('/ai/knowledge/ingest', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  searchKnowledge: (payload: { query: string; project_id?: string | null; top_k?: number }) =>
    apiFetch<{
      embedding_model: string
      retrieval_mode: string
      results: AICitationItem[]
    }>('/ai/knowledge/search', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  ask: (payload: {
    question: string
    project_id?: string | null
    work_order_id?: string | null
    history?: Array<{ role: 'user' | 'assistant'; content: string }>
  }) =>
    apiFetch<AskQuadeAIResponseRecord>('/ai/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  submitFeedback: (logId: string, rating: 1 | -1, comment?: string) =>
    apiFetch<{ status: string; log_id: string; rating: number }>(`/ai/feedback/${logId}`, {
      method: 'POST',
      body: JSON.stringify({ rating, comment }),
    }),
  escalateToQuestion: (logId: string, isBlocking = true, additionalNotes?: string) =>
    apiFetch<{ status: string; log_id: string; question_id: string; title: string }>(
      `/ai/escalate/${logId}`,
      {
        method: 'POST',
        body: JSON.stringify({ is_blocking: isBlocking, additional_notes: additionalNotes }),
      }
    ),
  analyzeDrawing: (workOrderId: string, useAdvanced72b = false, s3ImageUrl?: string) =>
    apiFetch<AIDrawingInspectionRecord>('/ai/analyze-drawing', {
      method: 'POST',
      body: JSON.stringify({
        work_order_id: workOrderId,
        use_advanced_72b: useAdvanced72b,
        s3_image_url: s3ImageUrl,
      }),
    }),
  getLatestDrawingInspection: (workOrderId: string) =>
    apiFetch<{ inspection: AIDrawingInspectionRecord | null }>(
      `/ai/drawing-intelligence/work-order/${workOrderId}`
    ),
  verifyDrawingInspection: (inspectionId: string) =>
    apiFetch<AIDrawingInspectionRecord>(`/ai/drawing-intelligence/${inspectionId}/verify`, {
      method: 'POST',
    }),
  invokeDevAssistant: (payload: {
    task_type: string
    prompt: string
    code_snippet?: string
  }) =>
    apiFetch<{
      log_id: string
      model: string
      task_type: string
      response: string
      isolated_environment: boolean
      employee_conversations_accessible: boolean
      auto_deployment_allowed: boolean
      requires_human_review: boolean
      latency_ms: number
    }>('/ai/dev-assistant', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getMonitoringDashboard: () =>
    apiFetch<AIMonitoringDashboardResponse>('/ai/monitoring/dashboard'),
}

export interface ProjectFolderRecord {
  id: string
  project_id: string
  name: string
  parent_id?: string | null
  s3_prefix: string
  created_by?: string | null
  created_at?: string | null
  updated_at?: string | null
}

export const projectFolderAPI = {
  list: (projectId: string) =>
    apiFetch<ProjectFolderRecord[]>(`/projects/${projectId}/folders`),
  create: (projectId: string, payload: { name: string; parent_id?: string | null }) =>
    apiFetch<ProjectFolderRecord>(`/projects/${projectId}/folders`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  rename: (projectId: string, folderId: string, name: string) =>
    apiFetch<ProjectFolderRecord>(`/projects/${projectId}/folders/${folderId}`, {
      method: 'PATCH',
      body: JSON.stringify({ name }),
    }),
  remove: (projectId: string, folderId: string) =>
    apiFetch<{ status: string; folder_id: string }>(
      `/projects/${projectId}/folders/${folderId}`,
      { method: 'DELETE' }
    ),
  getUploadUrl: (
    projectId: string,
    folderId: string,
    fileName: string,
    contentType = 'application/pdf'
  ) =>
    apiFetch<{
      folder_id: string
      s3_prefix: string
      s3_key: string
      upload_url: string
      method: string
      expires_in_seconds: number
    }>(`/projects/${projectId}/folders/${folderId}/upload-url`, {
      method: 'POST',
      body: JSON.stringify({ file_name: fileName, content_type: contentType }),
    }),
}

export interface InternalQCItemRecord {
  id?: string | null
  item_key: string
  item_label: string
  status: 'Pending' | 'Pass' | 'Fail' | 'N/A'
  comment: string
  evidence?: string
  checked_by?: string | null
  updated_at?: string | null
}

export interface InternalQCResponse {
  work_order_id: string
  work_order_code: string
  items: InternalQCItemRecord[]
  total_items: number
  completed_items: number
  failed_items: number
  pending_items: number
  is_ready_for_qc_submission: boolean
}

export const internalQcAPI = {
  get: (workOrderId: string) =>
    apiFetch<InternalQCResponse>(`/work-orders/${workOrderId}/internal-qc`),
  save: (
    workOrderId: string,
    items: Array<{ item_key: string; status: string; comment?: string; evidence?: string }>
  ) =>
    apiFetch<InternalQCResponse>(`/work-orders/${workOrderId}/internal-qc`, {
      method: 'POST',
      body: JSON.stringify({ items }),
    }),
  submitToQc: (
    workOrderId: string,
    payload?: { revision_label?: string; submission_notes?: string }
  ) =>
    apiFetch<{ status: string; work_order: WorkOrderRecord }>(
      `/work-orders/${workOrderId}/submit-to-qc`,
      {
        method: 'POST',
        body: JSON.stringify(payload || {}),
      }
    ),
}

export interface ProjectAnalyticsResponse {
  project_id: string
  project_number: string
  project_name: string
  completion_formula: string
  completed_wbs_tasks: number
  total_wbs_tasks: number
  completion_percent: number
  total_work_orders: number
  status_breakdown: Record<string, number>
  qc_rejection_reasons: Array<{ reason: string; count: number }>
  engineer_workload: Array<{
    engineer_id: string
    engineer_name: string
    estimated_hours: number
    actual_hours: number
    work_orders_count: number
    completed_work_orders: number
  }>
  estimated_vs_actual: {
    eng_estimated_hours: number
    eng_actual_hours: number
    qc_estimated_hours: number
    qc_actual_hours: number
    total_estimated_hours: number
    total_actual_hours: number
  }
  overdue_tasks_count: number
  revision_count: number
}

export const projectAnalyticsAPI = {
  get: (projectId: string) =>
    apiFetch<ProjectAnalyticsResponse>(`/projects/${projectId}/analytics`),
}




// ─── Client Portal, Profiles, Knowledge Base & Workflow Extension ────────────

export interface ClientDashboardData {
  project: {
    id: string;
    project_number: string;
    name: string;
    description?: string;
    client_name: string;
    project_manager: string;
    status: string;
    start_date: string;
    target_date: string;
    last_updated: string;
    overall_completion: number;
  };
  kpis: {
    total_rooms: number;
    total_elevations: number;
    total_blocks: number;
    completed_blocks: number;
    total_quantity: number;
    total_mockups: number;
    mockups_breakdown: { approved: number; pending: number };
    total_rfis: number;
    rfis_breakdown: { open: number; answered: number; awaiting_client: number };
    overall_completion_percentage: number;
  };
  workstreams: Array<{
    id: string;
    workstream: string;
    status: string;
    completion_percentage: number;
    client_remarks: string;
    last_updated: string;
  }>;
}

export interface ClientRoomItem {
  id: string;
  room_name: string;
  room_number: string;
  level: string;
  elevation_count: number;
  arch_plan_ref: string;
  arch_elevation_ref: string;
  work_type: string;
  product_type: string;
  elevation_type: string;
  mockup: string;
  mockup_required: boolean;
  mockup_status: string;
  remark_rcp: string;
  similar_type: string;
  status: string;
  elevations?: Array<{
    id: string;
    code: string;
    title: string;
    arch_reference: string;
    work_type: string;
    status: string;
  }>;
}

export interface ClientBlockItem {
  id: string;
  rfi_ref: string;
  arch_ref_name: string;
  mod: string;
  product_type: string;
  quantity: number;
  quantity_unit: string;
  status: string;
  is_overdue: boolean;
  milestones: {
    planned_submission: string;
    actual_submission: string;
    client_review: string;
    approval: string;
    required_on_site: string;
  };
}

export interface ClientRFIItem {
  id: string;
  rfi_ref: string;
  affected_room_elevation: string;
  change_type: string;
  count: number;
  remark: string;
  status: string;
  responsible_party: string;
  response_due_date: string;
  revision_number: number;
  client_action_required: boolean;
  created_at: string;
  updated_at: string;
}

export interface ClientDocumentItem {
  id: string;
  title: string;
  file_name?: string;
  category: string;
  file_size: string;
  mime_type?: string;
  s3_key?: string;
  version?: string;
  uploaded_by?: string;
  uploaded_at: string;
  last_updated?: string;
  status: string;
}

export interface ClientApprovalHistoryItem {
  id: string;
  document_name: string;
  client_user_name: string;
  action: string;
  comment?: string;
  created_at: string;
}

export interface ClientOverviewProject {
  id: string;
  project_number: string;
  name: string;
  client_name: string;
  site_location: string;
  status: string;
  workflow_state: string;
  progress: number;
  rooms: number;
  blocks: number;
  open_rfis: number;
  work_orders: number;
  submitted_at: string | null;
  needs_verification: boolean;
}

export interface ClientReturnedFile {
  id: string;
  project_id: string;
  project_name: string;
  file_name: string;
  category: string;
  returned_by: string;
  returned_at: string | null;
  s3_key: string;
  download_url: string;
}

export interface ClientOverviewData {
  total_projects: number;
  active_projects: number;
  pending_review: number;
  awaiting_verification: number;
  completed: number;
  open_rfis: number;
  average_progress: number;
  status_breakdown: Array<{ status: string; count: number }>;
  projects: ClientOverviewProject[];
  returned_files: ClientReturnedFile[];
}

export const clientPortalAPI = {
  getOverview: () => apiFetch<ClientOverviewData>('/client-portal/overview'),

  getDashboard: (projectId: string) =>
    apiFetch<ClientDashboardData>(`/client-portal/projects/${projectId}/dashboard`),

  getRooms: (projectId: string, params?: { level?: string; work_type?: string; status?: string; search?: string }) => {
    const q = new URLSearchParams();
    if (params?.level) q.append('level', params.level);
    if (params?.work_type) q.append('work_type', params.work_type);
    if (params?.status) q.append('status', params.status);
    if (params?.search) q.append('search', params.search);
    const qs = q.toString() ? `?${q.toString()}` : '';
    return apiFetch<{ total: number; rooms: ClientRoomItem[] }>(`/client-portal/projects/${projectId}/rooms${qs}`);
  },

  getBlocks: (projectId: string, params?: { status?: string; product_type?: string; search?: string }) => {
    const q = new URLSearchParams();
    if (params?.status) q.append('status', params.status);
    if (params?.product_type) q.append('product_type', params.product_type);
    if (params?.search) q.append('search', params.search);
    const qs = q.toString() ? `?${q.toString()}` : '';
    return apiFetch<{ total: number; blocks: ClientBlockItem[] }>(`/client-portal/projects/${projectId}/blocks${qs}`);
  },

  getRFIs: (projectId: string, params?: { status?: string; search?: string }) => {
    const q = new URLSearchParams();
    if (params?.status) q.append('status', params.status);
    if (params?.search) q.append('search', params.search);
    const qs = q.toString() ? `?${q.toString()}` : '';
    return apiFetch<{ total: number; rfis: ClientRFIItem[] }>(`/client-portal/projects/${projectId}/rfis${qs}`);
  },

  getDocuments: (projectId: string) =>
    apiFetch<{ documents: ClientDocumentItem[]; approval_history: ClientApprovalHistoryItem[] }>(
      `/client-portal/projects/${projectId}/documents`
    ),

  submitApproval: (projectId: string, payload: { document_name: string; action: string; comment?: string }) =>
    apiFetch<{ success: boolean; message: string; record_id: string }>(`/client-portal/projects/${projectId}/approve`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  createRoom: (
    projectId: string,
    payload: {
      room_name: string;
      room_number: string;
      level?: string;
      elevation_count?: number;
      arch_plan_ref?: string;
      arch_elevation_ref?: string;
      work_type?: string;
      product_type?: string;
      mockup_required?: boolean;
      status?: string;
    }
  ) =>
    apiFetch<{ success: boolean; room: ClientRoomItem }>(`/client-portal/projects/${projectId}/rooms`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  createBlock: (
    projectId: string,
    payload: {
      rfi_ref?: string;
      arch_ref_name: string;
      mod: string;
      product_type?: string;
      quantity?: number;
      quantity_unit?: string;
      status?: string;
    }
  ) =>
    apiFetch<{ success: boolean; block: ClientBlockItem }>(`/client-portal/projects/${projectId}/blocks`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  createRFI: (
    projectId: string,
    payload: {
      rfi_number?: string;
      affected_room_elevation: string;
      change_type?: string;
      affected_count?: number;
      remark: string;
      responsible_party?: string;
      client_action_required?: boolean;
    }
  ) =>
    apiFetch<{ success: boolean; rfi: ClientRFIItem }>(`/client-portal/projects/${projectId}/rfis`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  clarifyRFI: (projectId: string, rfiId: string, clarification: string) =>
    apiFetch<{ success: boolean; message: string; rfi: ClientRFIItem }>(
      `/client-portal/projects/${projectId}/rfis/${rfiId}/clarify`,
      {
        method: 'POST',
        body: JSON.stringify({ clarification }),
      }
    ),

  verifyProject: (projectId: string, payload?: { verified?: boolean; comments?: string }) =>
    apiFetch<{ success: boolean; project_id: string; verified: boolean; workflow_state: string; message: string }>(
      `/client-portal/projects/${projectId}/verify`,
      {
        method: 'POST',
        body: JSON.stringify(payload || { verified: true }),
      }
    ),
};

export interface Phase3ReviewQueueFile {
  id: string;
  file_name: string;
  file_type: string;
  category: string;
  s3_key: string;
  download_url: string;
  presigned_url: string;
  size_bytes?: number;
  mime_type?: string;
  uploaded_by?: string;
  created_at?: string | null;
}

export interface Phase3ReviewQueueItem {
  id: string;
  project_id: string;
  project_number: string;
  name: string;
  description: string;
  client_name: string;
  customer_name: string;
  client_email?: string;
  site_location: string;
  status: string;
  review_status: string;
  workflow_state: string;
  submitted_at: string | null;
  created_at: string | null;
  file_count: number;
  files: Phase3ReviewQueueFile[];
  documents: Phase3ReviewQueueFile[];
}

export interface ExtractedPdfDetailsResponse {
  success: boolean;
  pages_scanned: number;
  source_files: string[];
  detected_sheets: string[];
  extracted_fields: string[];
  details: {
    name: string;
    client_company: string;
    client_contact: string;
    contact_email: string;
    site_location: string;
    project_type: string;
    target_date: string;
    priority: 'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT' | string;
    material_specs: string;
    description: string;
    submission_notes: string;
  };
}

export const phase3IntakeAPI = {
  extractPdfDetails: async (files: File[]): Promise<ExtractedPdfDetailsResponse> => {
    const fd = new FormData();
    files.forEach((file) => fd.append('files', file));
    const token = tokenManager.get();
    const res = await fetch(`${API_BASE}/client/projects/extract-pdf-details`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: fd,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to extract details from PDF' }));
      throw new Error(err.detail || 'Failed to extract details from PDF');
    }
    return res.json();
  },

  createProject: (payload: {
    name: string;
    description: string;
    client_contact: string;
    client_company?: string;
    contact_email?: string;
    site_location: string;
    project_type?: string;
    target_date?: string;
    priority?: string;
    material_specs?: string;
    submission_notes?: string;
  }) =>
    apiFetch<{
      success: boolean;
      project_id: string;
      id: string;
      project_number: string;
      name: string;
      status: string;
    }>('/client/projects', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  requestFileUploadUrl: (
    projectId: string,
    payload: {
      file_name: string;
      file_type: 'Arch PDF' | 'CAD' | 'PMWB' | 'CTA';
      content_type: string;
    }
  ) =>
    apiFetch<{
      presigned_url: string;
      upload_url: string;
      s3_key: string;
      bucket: string;
      file_name: string;
      file_type: string;
      content_type: string;
      expires_in: number;
      mandatory: boolean;
    }>(`/client/projects/${projectId}/files`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  finalizeProject: (
    projectId: string,
    files: Array<{
      file_name: string;
      file_type: string;
      s3_key: string;
      content_type?: string;
      size_bytes?: number;
    }>
  ) =>
    apiFetch<{
      success: boolean;
      project_id: string;
      status: string;
      files_saved: number;
      files: Phase3ReviewQueueFile[];
    }>(`/client/projects/${projectId}/finalize`, {
      method: 'POST',
      body: JSON.stringify({ files }),
    }),

  getAdminReviewQueue: () => apiFetch<Phase3ReviewQueueItem[]>('/admin/review-queue'),

  approveProject: (projectId: string, notes?: string) =>
    apiFetch<{ status: string; project_id: string; review_status: string; workflow_state: string }>(
      `/admin/projects/${projectId}/approve`,
      {
        method: 'POST',
        body: JSON.stringify({ notes: notes || null }),
      }
    ),

  rejectProject: (projectId: string, reason: string) =>
    apiFetch<{ status: string; project_id: string; review_status: string; workflow_state: string }>(
      `/admin/projects/${projectId}/reject`,
      {
        method: 'POST',
        body: JSON.stringify({ reason }),
      }
    ),

  completeProjectForClientVerification: (projectId: string, summary_notes?: string) =>
    apiFetch<{ success: boolean; project_id: string; status: string; workflow_state: string; message: string }>(
      `/admin/projects/${projectId}/complete`,
      {
        method: 'POST',
        body: JSON.stringify({ summary_notes }),
      }
    ),
};

export interface KnowledgeArticleItem {
  id: string;
  category: string;
  category_id: string;
  title: string;
  slug: string;
  short_description: string;
  content: string;
  reading_time_min: number;
  is_popular: boolean;
  is_video_tutorial: boolean;
  video_url?: string;
  tags: string[];
  contextual_module?: string;
  created_at: string;
}

export interface KnowledgeCategoryItem {
  id: string;
  label: string;
  count?: number;
  icon?: string;
}

export interface AssistantAnswerResponse {
  found: boolean;
  answer: string;
  primary_guide?: {
    title: string;
    slug: string;
    category: string;
  };
  related_articles: Array<{
    title: string;
    slug: string;
    category: string;
  }>;
  suggested_questions: string[];
}

export interface ClientLearningProgressData {
  tour_completed: boolean;
  tour_step: number;
  viewed_count: number;
  total_articles: number;
  learning_percentage: number;
}

export const knowledgeBaseAPI = {
  getArticles: (params?: { category_id?: string; search?: string; popular_only?: boolean; contextual_module?: string }) => {
    const q = new URLSearchParams();
    if (params?.category_id) q.append('category_id', params.category_id);
    if (params?.search) q.append('search', params.search);
    if (params?.popular_only) q.append('popular_only', 'true');
    if (params?.contextual_module) q.append('contextual_module', params.contextual_module);
    const qs = q.toString() ? `?${q.toString()}` : '';
    return apiFetch<{ total: number; categories: KnowledgeCategoryItem[]; articles: KnowledgeArticleItem[] }>(
      `/knowledge-base/articles${qs}`
    );
  },

  getArticle: (slugOrId: string) =>
    apiFetch<KnowledgeArticleItem>(`/knowledge-base/articles/${slugOrId}`),

  askAssistant: (query: string) =>
    apiFetch<AssistantAnswerResponse>('/knowledge-base/assistant/ask', {
      method: 'POST',
      body: JSON.stringify({ query }),
    }),

  getProgress: () =>
    apiFetch<ClientLearningProgressData>('/knowledge-base/progress'),

  updateTour: (tour_completed: boolean, tour_step: number) =>
    apiFetch<{ success: boolean; tour_completed: boolean }>('/knowledge-base/progress/tour', {
      method: 'POST',
      body: JSON.stringify({ tour_completed, tour_step }),
    }),

  submitSupportTicket: (payload: { project_id?: string; project_name?: string; topic: string; subject: string; description: string }) =>
    apiFetch<{ success: boolean; ticket_number: string; message: string }>('/knowledge-base/support', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getMyTickets: () =>
    apiFetch<{ total: number; tickets: Array<{ id: string; ticket_number: string; topic: string; subject: string; project_name: string; status: string; created_at: string }> }>(
      '/knowledge-base/support/my-tickets'
    ),
};

export interface ClientProfileRecord {
  id: string;
  client_name: string;
  company_name: string;
  email: string;
  phone: string;
  website: string;
  project_name: string;
  project_description: string;
  start_date: string | null;
  expected_deadline: string | null;
  status: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface ClientProfilePayload {
  client_name: string;
  company_name: string;
  email: string;
  phone: string;
  website?: string;
  project_name: string;
  project_description?: string;
  start_date?: string;
  expected_deadline?: string;
}

export const clientProfileAPI = {
  list: (q?: string) =>
    apiFetch<{ clients: ClientProfileRecord[] }>(`/client-portal/clients${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  get: (id: string) =>
    apiFetch<{ client: ClientProfileRecord }>(`/client-portal/clients/${id}`),
  create: (payload: ClientProfilePayload) =>
    apiFetch<{ success: boolean; message: string; client: ClientProfileRecord; project_id: string }>(
      '/client-portal/clients',
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  update: (id: string, payload: Partial<ClientProfilePayload> & { status?: string }) =>
    apiFetch<{ success: boolean; message: string; client: ClientProfileRecord }>(
      `/client-portal/clients/${id}`,
      { method: 'PUT', body: JSON.stringify(payload) }
    ),
  delete: (id: string) =>
    apiFetch<{ success: boolean; message: string }>(`/client-portal/clients/${id}`, { method: 'DELETE' }),
};

export interface WorkflowEstimation {
  id?: string;
  project_id: string;
  material_cost: number;
  material_notes?: string;
  total_quantity: number;
  quantity_summary?: string;
  labour_hours: number;
  labour_cost: number;
  total_estimated_cost: number;
  estimated_duration_days: number;
  internal_notes?: string;
  client_notes?: string;
  publish_status: string;
  has_published_snapshot?: boolean;
  published_at?: string | null;
}

export interface WorkflowMilestone {
  id: string;
  project_id: string;
  title: string;
  description?: string;
  phase: string;
  assigned_to?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  progress: number;
  status: string;
  publish_status: string;
  is_client_visible: boolean;
}

export const workflowExtAPI = {
  submitClientProject: async (formData: FormData) => {
    const token = tokenManager.get();
    const res = await fetch(`${API_BASE}/workflow-ext/client/submit-project`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: formData,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Submission failed' }));
      throw new Error(err.detail || 'Submission failed');
    }
    return res.json();
  },
  listClientProjects: () => apiFetch<any[]>('/workflow-ext/client/projects'),
  getClientPublishedProject: (projectId: string) =>
    apiFetch<any>(`/workflow-ext/client/projects/${projectId}`),
  getEstimation: (projectId: string) =>
    apiFetch<WorkflowEstimation>(`/workflow-ext/projects/${projectId}/estimation`),
  saveEstimation: (projectId: string, payload: Partial<WorkflowEstimation>) =>
    apiFetch<{ message: string; publish_status: string; total_estimated_cost: number }>(
      `/workflow-ext/projects/${projectId}/estimation`,
      { method: 'PUT', body: JSON.stringify(payload) }
    ),
  listMilestones: (projectId: string) =>
    apiFetch<WorkflowMilestone[]>(`/workflow-ext/projects/${projectId}/milestones`),
  createMilestone: (projectId: string, payload: Partial<WorkflowMilestone>) =>
    apiFetch<{ id: string; title: string; publish_status: string }>(
      `/workflow-ext/projects/${projectId}/milestones`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  updateMilestone: (projectId: string, milestoneId: string, payload: Partial<WorkflowMilestone>) =>
    apiFetch<{ id: string; progress: number; project_progress: number; publish_status: string }>(
      `/workflow-ext/projects/${projectId}/milestones/${milestoneId}`,
      { method: 'PUT', body: JSON.stringify(payload) }
    ),
  publishToClient: (projectId: string, sections: string[] = ['all'], notes?: string) =>
    apiFetch<{ message: string; sections: string[] }>(
      `/workflow-ext/admin/projects/${projectId}/publish`,
      { method: 'POST', body: JSON.stringify({ sections, notes }) }
    ),
  postUpdate: (projectId: string, title: string, content: string, update_type = 'Progress') =>
    apiFetch<{ id: string; publish_status: string }>(
      `/workflow-ext/projects/${projectId}/updates`,
      { method: 'POST', body: JSON.stringify({ title, content, update_type }) }
    ),
  getApprovalHistory: (projectId: string) =>
    apiFetch<any[]>(`/workflow-ext/projects/${projectId}/approval-history`),
};

// ─── Phase 2: Role-Specific Dashboard Analytics APIs ─────────────────────────
export interface AdminDashboardData {
  total_projects: number;
  active_work_orders: number;
  pending_qc: number;
  total_hours: number;
  project_status_breakdown: Array<{ status: string; count: number }>;
  weekly_hours: Array<{ day: string; date: string; hours: number }>;
  recent_projects: Array<{
    id: string;
    project_number: string;
    name: string;
    status: string;
    priority: string;
    progress: number;
    due_date: string | null;
    created_at: string | null;
  }>;
}

export interface PEDashboardData {
  unassigned_work_orders: number;
  pending_estimations: number;
  rejected_by_qc: number;
  engineer_workload: Array<{
    engineer_id: string;
    engineer_name: string;
    assigned_hours: number;
  }>;
  unassigned_list: Array<{
    id: string;
    project_id: string;
    wo_number: string;
    code: string;
    title: string;
    room_name: string;
    status: string;
    priority: string;
    estimated_hours: number;
    due_date: string | null;
  }>;
}

export interface EngineerDashboardData {
  my_tasks_today: number;
  my_hours_logged: number;
  action_required: Array<{
    id: string;
    project_id: string;
    wo_number: string;
    code: string;
    room_name: string;
    qc_notes: string;
    updated_at: string | null;
  }>;
  today_tasks: Array<{
    id: string;
    work_order_id: string;
    project_id: string;
    code: string;
    title: string;
    room_name: string;
    status: string;
    estimated_hours: number;
    actual_hours: number;
    due_date: string | null;
  }>;
}

export interface QCDashboardData {
  pending_reviews: number;
  approved_today: number;
  rejected_today: number;
  queue: Array<{
    id: string;
    project_id: string;
    wo_number: string;
    code: string;
    room_name: string;
    engineer_name: string;
    submitted_date: string | null;
    priority: string;
  }>;
  recent_history: Array<{
    id: string;
    work_order_id: string;
    project_id: string | null;
    wo_code: string;
    action: 'Approved' | 'Rejected';
    notes: string;
    timestamp: string | null;
  }>;
}

export const dashboardAPI = {
  getAdmin: () => apiFetch<AdminDashboardData>('/dashboard/admin'),
  getProductEngineer: () => apiFetch<PEDashboardData>('/dashboard/product-engineer'),
  getEngineer: () => apiFetch<EngineerDashboardData>('/dashboard/engineer'),
  getQC: () => apiFetch<QCDashboardData>('/dashboard/qc'),
};

// ─── Phase 5: Engineer Workspace, WBS Timers & Internal QC ───────────────────

export interface EngineerWorkOrderDetailResponse {
  work_order: WorkOrderRecord;
  project: {
    id: string;
    project_number: string;
    name: string;
    site_location: string;
  };
  breakdowns: Array<{
    id: string;
    work_order_id: string;
    task_name: string;
    task_type: string;
    estimated_hours: number;
    actual_hours: number;
    status: string;
    assigned_user_id: string | null;
    sequence_order: number;
  }>;
  sheets: Array<{
    sheet_id: string;
    title: string;
    status: 'Pending Upload' | 'Uploaded' | 'Approved';
    file_count: number;
    latest_file: {
      id: string;
      file_name: string;
      view_url: string;
      download_url: string;
    } | null;
  }>;
  uploaded_files: Array<{
    id: string;
    source: string;
    file_name: string;
    sheet_id: string;
    s3_key: string;
    mime_type: string;
    version_label: string;
    view_url: string;
    download_url: string;
    created_at: string | null;
  }>;
  time_logs: Array<{
    id: string;
    work_order_id: string;
    breakdown_id: string | null;
    user_id: string;
    start_time: string | null;
    end_time: string | null;
    duration_minutes: number | null;
    hours: number;
    is_running: boolean;
    elapsed_seconds: number;
    notes: string;
  }>;
  active_timer: {
    id: string;
    work_order_id: string;
    breakdown_id: string | null;
    start_time: string | null;
    is_running: boolean;
    elapsed_seconds: number;
    notes: string;
  } | null;
  internal_qc: {
    items: Array<{
      id: string | null;
      item_key: string;
      item_label: string;
      status: 'Pass' | 'Fail' | 'N/A' | 'Pending';
      comment: string;
      evidence: string;
      checked_by: string | null;
      updated_at: string | null;
    }>;
    total_items: number;
    passed_items: number;
    failed_items: number;
    all_passed: boolean;
    can_submit_to_qc: boolean;
  };
  qc_feedback?: {
    is_rejected: boolean;
    redline_notes: string;
    ai_explanation: string;
    failed_rules: Array<{
      rule_id: string;
      condition?: string;
      condition_id?: string | null;
      bounding_box?: number[] | null;
      actual_value?: string;
      expected_value?: string;
      page_number?: number | null;
      message?: string;
    }>;
    rejected_by?: string | null;
    rejected_at?: string | null;
  };
}

export const engineerPhase5API = {
  listWorkOrders: (includeAll = false) =>
    apiFetch<{ items: WorkOrderRecord[]; total: number }>(
      `/engineer/work-orders${includeAll ? '?include_all=true' : ''}`
    ),

  getDetails: (workOrderId: string) =>
    apiFetch<EngineerWorkOrderDetailResponse>(`/work-orders/${workOrderId}/details`),

  startTimer: (workOrderId: string, breakdownId?: string, notes?: string) =>
    apiFetch<{
      id: string;
      work_order_id: string;
      breakdown_id: string | null;
      start_time: string;
      is_running: boolean;
    }>(`/work-orders/${workOrderId}/timer/start`, {
      method: 'POST',
      body: JSON.stringify({
        ...(breakdownId ? { breakdown_id: breakdownId } : {}),
        ...(notes ? { notes } : {}),
      }),
    }),

  stopTimer: (workOrderId: string) =>
    apiFetch<{
      id: string;
      work_order_id: string;
      breakdown_id: string | null;
      duration_minutes: number;
      actual_hours: number;
      is_running: boolean;
    }>(`/work-orders/${workOrderId}/timer/stop`, {
      method: 'POST',
    }),

  getInternalQC: (workOrderId: string) =>
    apiFetch<any>(`/work-orders/${workOrderId}/internal-qc`),

  saveInternalQC: (
    workOrderId: string,
    items: Array<{ item_key: string; status: string; comment?: string }>
  ) =>
    apiFetch<any>(`/work-orders/${workOrderId}/internal-qc`, {
      method: 'POST',
      body: JSON.stringify({ items }),
    }),

  submitToQC: (workOrderId: string, payload?: { revision_label?: string; submission_notes?: string }) =>
    apiFetch<{ status: string; work_order: WorkOrderRecord }>(`/work-orders/${workOrderId}/submit-to-qc`, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    }),
};

// ─── S3-Backed Automated QC Review Engine (R1-R6 + B1) ──────────────────────

export interface QCAutomationCondition {
  condition_id: string;
  condition_name: string;
  description: string;
  expected: string;
  actual: string;
  result: 'TRUE' | 'FALSE' | 'REVIEW';
  message: string;
  page_number?: number | null;
  bbox?: [number, number, number, number] | null;
}

export interface QCAutomationCheck {
  rule_id: string;
  rule_name?: string | null;
  status: 'PASS' | 'FAIL' | 'REVIEW' | 'WARNING';
  message: string;
  confidence: number;
  page_number?: number | null;
  bbox?: [number, number, number, number] | null;
  details?: Record<string, any> | null;
  conditions: QCAutomationCondition[];
}

export interface QCAutomationReportResponse {
  report_id: string;
  inspection_id?: string | null;
  work_order_id?: string | null;
  work_order_code?: string | null;
  file_name: string;
  overall_status: 'PASS' | 'FAIL' | 'REVIEW' | 'WARNING';
  readiness_score: number;
  source_storage?: {
    s3_bucket: string;
    s3_key: string;
    stored_in_s3: boolean;
    presigned_url: string;
  };
  created_by?: string;
  created_at?: string;
  report: {
    file: string;
    report_id?: string;
    overall_status: 'PASS' | 'FAIL' | 'REVIEW' | 'WARNING';
    pages: Array<{
      page: number;
      sheet_number?: string | null;
      width: number;
      height: number;
      checks: QCAutomationCheck[];
      title_block?: Record<string, any> | null;
      drawing_views: Array<Record<string, any>>;
    }>;
    document_checks: QCAutomationCheck[];
    all_conditions: QCAutomationCondition[];
    condition_summary: {
      total_conditions: number;
      true_count: number;
      false_count: number;
      review_count: number;
    };
    summary: {
      total_pages: number;
      total_checks: number;
      pass_count: number;
      fail_count: number;
      review_count: number;
      warning_count: number;
    };
    generated_at: string;
  };
}

export interface QCAutomationHistoryItem {
  report_id: string;
  work_order_id?: string | null;
  work_order_code?: string | null;
  file_name: string;
  overall_status: string;
  readiness_score: number;
  total_pages: number;
  true_count: number;
  false_count: number;
  stored_in_s3: boolean;
  s3_key: string;
  created_by: string;
  created_at: string | null;
}

export const qcAutomationAPI = {
  analyzePdf: async (file: File, workOrderId?: string): Promise<QCAutomationReportResponse> => {
    const formData = new FormData();
    formData.append('file', file);
    if (workOrderId) formData.append('work_order_id', workOrderId);
    const token = tokenManager.get();
    const res = await fetch(`${API_BASE}/qc-automation/analyze`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: formData,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
      throw new Error(err.detail || `Automated QC failed (${res.status})`);
    }
    return res.json();
  },

  runForWorkOrder: (workOrderId: string) =>
    apiFetch<QCAutomationReportResponse>(`/qc-automation/work-orders/${workOrderId}/run`, {
      method: 'POST',
    }),

  getLatestForWorkOrder: (workOrderId: string, autoRun = true) =>
    apiFetch<QCAutomationReportResponse>(
      `/qc-automation/work-orders/${workOrderId}/latest?auto_run=${autoRun ? 'true' : 'false'}`
    ),

  fetchSourcePdf: async (reportId: string): Promise<{ blobUrl: string; arrayBuffer: ArrayBuffer }> => {
    const token = tokenManager.get();
    const res = await fetch(`${API_BASE}/qc-automation/reports/${reportId}/source-pdf`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      throw new Error(`Could not load drawing PDF (${res.status})`);
    }
    const blob = await res.blob();
    const arrayBuffer = await blob.arrayBuffer();
    const blobUrl = URL.createObjectURL(blob);
    return { blobUrl, arrayBuffer };
  },

  fetchPageImage: async (reportId: string, pageNum: number, dpi = 150): Promise<string> => {
    const token = tokenManager.get();
    const res = await fetch(
      `${API_BASE}/qc-automation/reports/${reportId}/page/${pageNum}?dpi=${dpi}`,
      {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      }
    );
    if (!res.ok) {
      throw new Error(`Could not render page ${pageNum} image (${res.status})`);
    }
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },

  listReports: () =>
    apiFetch<{ items: QCAutomationHistoryItem[]; total: number }>('/qc-automation/reports'),

  getReport: (reportId: string) =>
    apiFetch<QCAutomationReportResponse>(`/qc-automation/reports/${reportId}`),

  downloadReportFile: async (reportId: string, format: 'pdf' | 'csv') => {
    const token = tokenManager.get();
    const res = await fetch(`${API_BASE}/qc-automation/reports/${reportId}/${format}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error(`Failed to export ${format.toUpperCase()} report`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `QUADE_QC_Audit_${reportId.slice(0, 8)}.${format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  },

  aiExplain: (
    workOrderId: string,
    failedRules: Array<{
      rule_id: string;
      condition?: string;
      condition_id?: string | null;
      bounding_box?: number[] | null;
      actual_value?: string;
      expected_value?: string;
      page_number?: number | null;
      message?: string;
    }>
  ) =>
    apiFetch<{
      work_order_id: string;
      work_order_code: string;
      explanation: string;
      provider: string;
      model_id: string;
      is_live_llm: boolean;
      failed_rules_count: number;
    }>(`/qc-automation/work-orders/${workOrderId}/ai-explain`, {
      method: 'POST',
      body: JSON.stringify({ failed_rules: failedRules }),
    }),

  rejectWorkOrder: (
    workOrderId: string,
    payload: {
      failed_rules: Array<{
        rule_id: string;
        condition?: string;
        condition_id?: string | null;
        bounding_box?: number[] | null;
        actual_value?: string;
        expected_value?: string;
        page_number?: number | null;
        message?: string;
      }>;
      redline_notes: string;
      ai_explanation?: string;
    }
  ) =>
    apiFetch<{
      success: boolean;
      work_order_id: string;
      work_order_code: string;
      eng_status: string;
      qc_status: string;
      status: string;
      notified_engineer_id: string | null;
      ws_broadcast: boolean;
      message: string;
    }>(`/qc-automation/work-orders/${workOrderId}/reject`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

// ══════════════════════════════════════════════════════════════════════════════
// PHASE 7: EXECUTIVE BUSINESS ANALYTICS API
// ══════════════════════════════════════════════════════════════════════════════

export interface ProjectProfitabilityItem {
  project_id: string;
  project_name: string;
  estimated_hours: number;
  actual_hours: number;
  variance_hours: number;
}

export interface ProfitabilityAnalyticsResponse {
  total_estimated_hours: number;
  total_actual_hours: number;
  efficiency_ratio: number;
  project_profitability: ProjectProfitabilityItem[];
}

export interface EngineerPerformanceStat {
  engineer_id: string;
  name: string;
  email: string;
  total_tasks_completed: number;
  total_hours_logged: number;
  qc_rejections: number;
}

export interface EngineerPerformanceResponse {
  engineer_stats: EngineerPerformanceStat[];
}

export interface TopFailedRuleItem {
  rule_id: string;
  rule_name: string;
  count: number;
}

export interface QCInsightsResponse {
  total_work_orders: number;
  rejected_work_orders: number;
  rejection_rate: number;
  top_failed_rules: TopFailedRuleItem[];
  avg_time_in_qc: number;
}

export const analyticsAPI = {
  getProfitability: () =>
    apiFetch<ProfitabilityAnalyticsResponse>('/analytics/profitability'),
  getEngineerPerformance: () =>
    apiFetch<EngineerPerformanceResponse>('/analytics/engineer-performance'),
  getQCInsights: () =>
    apiFetch<QCInsightsResponse>('/analytics/qc-insights'),
  getEmployeeKpi: (userId: string) =>
    apiFetch<EmployeeKpiDetail>(`/analytics/employee-kpi/${userId}`),
  getAllEmployeesKpi: () =>
    apiFetch<{ employees: EmployeeKpiDetail[]; total: number }>('/analytics/all-employees-kpi'),
};

// ══════════════════════════════════════════════════════════════════════════════
// PHASE 9: DAILY LOGS, KPI ENGINE, ENGAGEMENT & BLUEBEAM INTEGRATIONS
// ══════════════════════════════════════════════════════════════════════════════

export interface DailyLogRecord {
  id: string;
  user_id: string;
  date: string;
  morning_plan?: string | null;
  eod_summary?: string | null;
  incomplete_reason?: string | null;
  total_hours: number;
  logged_hours_today: number;
  tasks_completed_today: number;
  status: 'Working' | 'Completed' | string;
  check_in_at?: string | null;
  check_out_at?: string | null;
  created_at?: string | null;
}

export interface SnapShortItem {
  id: string;
  user_id: string;
  author_name: string;
  author_role: string;
  content: string;
  created_at?: string | null;
}

export interface DailyQuoteResponse {
  date: string;
  text: string;
  author: string;
  category: string;
}

export interface EngagementAchievementsResponse {
  unlocked: boolean;
  banner_text?: string | null;
  yesterday_completion_pct: number;
  achievements: Array<{
    id: string;
    achievement_type: string;
    awarded_at?: string | null;
  }>;
}

export interface EmployeeKpiDetail {
  user_id: string;
  name: string;
  email: string;
  role: string;
  login_streak: number;
  avg_completion_time: number;
  avg_estimated_time: number;
  error_count: number;
  error_rate: number;
  tasks_completed: number;
  total_work_orders: number;
  kpi_score: number;
  badges?: string[];
  failed_rules: Array<{ rule_name: string; count: number }>;
}

export const dailyLogAPI = {
  getToday: () =>
    apiFetch<{ exists: boolean; log: DailyLogRecord | null }>('/employee/daily-log/today'),
  checkIn: (morning_plan: string) =>
    apiFetch<DailyLogRecord>('/employee/daily-log/check-in', {
      method: 'POST',
      body: JSON.stringify({ morning_plan }),
    }),
  checkOut: (eod_summary: string, incomplete_reason?: string) =>
    apiFetch<DailyLogRecord>('/employee/daily-log/check-out', {
      method: 'POST',
      body: JSON.stringify({ eod_summary, incomplete_reason: incomplete_reason || undefined }),
    }),
};

export const engagementAPI = {
  listSnaps: (limit = 15) =>
    apiFetch<{ items: SnapShortItem[] }>(`/feed/snap?limit=${limit}`),
  createSnap: (content: string) =>
    apiFetch<SnapShortItem>('/feed/snap', {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),
  getQuote: () => apiFetch<DailyQuoteResponse>('/engagement/quote'),
  getAchievements: () => apiFetch<EngagementAchievementsResponse>('/engagement/achievements'),
  getBluebeamDeepLink: (params: { s3_key?: string; doc_id?: string; file_url?: string }) => {
    const qs = new URLSearchParams();
    if (params.s3_key) qs.set('s3_key', params.s3_key);
    if (params.doc_id) qs.set('doc_id', params.doc_id);
    if (params.file_url) qs.set('file_url', params.file_url);
    return apiFetch<{ deep_link: string; presigned_url: string; fallback_message: string }>(
      `/bluebeam/deep-link?${qs.toString()}`
    );
  },
};




