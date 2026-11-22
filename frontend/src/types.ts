export type Role = 'hr_viewer' | 'hr_analyst' | 'hr_admin'

export interface Me {
  key_id: string
  role: Role
  tenant: string
}

export interface Employee {
  id: string
  employee_number: string
  first_name: string
  last_name: string
  email: string
  hire_date: string
  employment_status: string
  employment_type: string
  department: string
  position: string
  location: string
}

export interface EmployeeList {
  items: Employee[]
  total: number
  limit: number
  offset: number
}

export interface EmployeeDetail extends Employee {
  manager: string | null
  skills: string[]
  certifications: string[]
}

export interface DepartmentSummary {
  department: string
  employee_count: number
}

export interface StatusSummary {
  status: string
  employee_count: number
}

export interface ExpiringCertification {
  employee_id: string
  employee_name: string
  email: string
  department: string
  certification: string
  expires_on: string
}

export interface TurnoverSummary {
  department: string
  period_start: string
  period_end: string
  departures: number
  hires: number
  turnover_rate: number
}

export interface Policy {
  id: string
  title: string
  category: string
  version: string
  effective_date: string
  status: string
}

export interface PolicyHit {
  policy_id: string
  title: string
  category: string
  chunk_index: number
  content: string
  score: number
}

export interface PolicySearchResponse {
  hits: PolicyHit[]
  query: string
}

export interface Citation {
  policy_id: string
  title: string
  category: string
  chunk_index: number
  excerpt: string
}

export interface AgentStep {
  agent: string
  step: string
  operation: string | null
}

export interface ChatResponse {
  answer: string
  session_id: string
  route: string
  citations: Citation[]
  steps: AgentStep[]
  data: unknown
  degraded: boolean
}

export interface ConversationSession {
  id: string
  title: string
  created_at: string
  updated_at: string
}

export interface ConversationMessage {
  id: string
  sequence: number
  role: 'user' | 'assistant'
  content: string
  resolved_question: string | null
  route: string | null
  degraded: boolean
  created_at: string
}

export interface ConversationHistory {
  session_id: string
  title: string
  summary: string
  messages: ConversationMessage[]
}

export interface ConversationSessionList {
  items: ConversationSession[]
  total: number
}
