export const jobTypes = ['email', 'webhook', 'report', 'batch'] as const
export const statuses = [
  'scheduled',
  'pending',
  'processing',
  'completed',
  'failed',
  'cancelled',
] as const
export type JobType = (typeof jobTypes)[number]
export type JobStatus = (typeof statuses)[number]
export type Json = null | boolean | number | string | Json[] | { [key: string]: Json }
export interface Submission {
  type: JobType
  payload: Record<string, Json>
  priority: number
  scheduled_at?: string | null
}
export interface Job extends Submission {
  id: string
  status: JobStatus
  attempts: number
  max_attempts: number
  retry_cycle: number
  progress: { completed_items: number; total_items: number; percent: number } | null
  result: Record<string, Json> | null
  error: { code: string; message: string } | null
  available_at: string
  created_at: string
  started_at: string | null
  finished_at: string | null
}
export interface JobPage {
  items: Job[]
  limit: number
  offset: number
  next_offset: number | null
}
interface Observation {
  reason: string | null
}
export interface Health {
  status: 'healthy' | 'degraded' | 'unavailable'
  checked_at: string
  reasons: string[]
  dependencies: Record<'database' | 'broker', Observation & { status: 'up' | 'down' | 'unknown' }>
  workers: Observation & { fresh: { idle: number; busy: number; draining: number } | null }
  jobs: Observation & { counts: Record<JobStatus, number> | null }
  queue: Observation & { ready_messages: number | null }
  outbox: Observation & { outstanding_intents: number | null }
}
export interface Workload {
  request_id: string
  counts: Record<JobType, number>
  priority: number
}
export interface WorkloadResult {
  request_id: string
  total: number
  job_ids: string[]
  replayed: boolean
}

export const samplePayloads: Record<JobType, Record<string, Json>> = {
  email: { to: 'reviewer@example.com', subject: 'Hello from QueueKit', body: 'Welcome!' },
  webhook: { url: 'https://example.com/hook', data: { event: 'created' } },
  report: { report_type: 'sales', parameters: { month: '2026-12' } },
  batch: { items: [{ id: 'a' }, { id: 'b' }, { id: 'c' }] },
}
