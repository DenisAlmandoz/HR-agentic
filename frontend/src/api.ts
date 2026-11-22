import type {
  ChatResponse,
  ConversationHistory,
  ConversationSession,
  ConversationSessionList,
  DepartmentSummary,
  EmployeeDetail,
  EmployeeList,
  ExpiringCertification,
  Me,
  Policy,
  PolicySearchResponse,
  StatusSummary,
  TurnoverSummary,
} from './types'

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8080'

export const API_KEYS = {
  viewer: 'dev-viewer-key',
  admin: 'dev-admin-key',
} as const

type KeyChoice = keyof typeof API_KEYS

interface ErrorPayload {
  error?: { code: string; message: string }
  detail?: unknown
}

export class ApiFailure extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiFailure'
    this.status = status
    this.code = code
  }
}

async function request<T>(path: string, key: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        'X-API-Key': key,
        ...init?.headers,
      },
    })
  } catch {
    throw new ApiFailure(0, 'network_error', `Cannot reach ${BASE_URL}. Is the API running?`)
  }

  if (!response.ok) {
    let payload: ErrorPayload = {}
    try {
      payload = (await response.json()) as ErrorPayload
    } catch {
      payload = {}
    }
    const message = payload.error?.message ?? `Request failed with status ${response.status}`
    throw new ApiFailure(response.status, payload.error?.code ?? 'http_error', message)
  }

  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [name, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') {
      search.set(name, String(value))
    }
  }
  const encoded = search.toString()
  return encoded ? `?${encoded}` : ''
}

export const api = {
  baseUrl: BASE_URL,
  health: (key: string) => request<{ status: string }>('/healthz', key),
  me: (key: string) => request<Me>('/v1/me', key),
  employees: (
    key: string,
    params: { limit: number; offset: number; department?: string; status?: string; skill?: string },
  ) => request<EmployeeList>(`/v1/employees${query({ ...params })}`, key),
  employee: (key: string, id: string) => request<EmployeeDetail>(`/v1/employees/${id}`, key),
  departments: (key: string) =>
    request<DepartmentSummary[]>('/v1/analytics/departments', key),
  statuses: (key: string) => request<StatusSummary[]>('/v1/analytics/statuses', key),
  expiring: (key: string, withinDays: number) =>
    request<ExpiringCertification[]>(
      `/v1/analytics/certifications/expiring${query({ within_days: withinDays })}`,
      key,
    ),
  turnover: (key: string) => request<TurnoverSummary[]>('/v1/analytics/turnover', key),
  policies: (key: string) => request<Policy[]>('/v1/policies', key),
  searchPolicies: (key: string, searchQuery: string, topK: number) =>
    request<PolicySearchResponse>(
      `/v1/policies/search${query({ query: searchQuery, top_k: topK })}`,
      key,
      { method: 'POST' },
    ),
  chat: (key: string, question: string, sessionId?: string) =>
    request<ChatResponse>('/v1/chat', key, {
      method: 'POST',
      body: JSON.stringify(sessionId ? { question, session_id: sessionId } : { question }),
    }),
  conversations: (key: string) => request<ConversationSessionList>('/v1/conversations', key),
  conversation: (key: string, sessionId: string) =>
    request<ConversationSession>(`/v1/conversations/${sessionId}`, key),
  messages: (key: string, sessionId: string) =>
    request<ConversationHistory>(`/v1/conversations/${sessionId}/messages`, key),
  deleteConversation: (key: string, sessionId: string) =>
    request<void>(`/v1/conversations/${sessionId}`, key, { method: 'DELETE' }),
}

export function keyFor(choice: KeyChoice): string {
  return API_KEYS[choice]
}
