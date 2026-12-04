import type { Job, JobPage, Submission, Workload, WorkloadResult } from './types'

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public code = '',
  ) {
    super(message)
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const timeout = new AbortController()
  const timer = setTimeout(() => timeout.abort(), 15_000)
  try {
    const response = await fetch(`/api${path}`, {
      ...options,
      signal: options.signal ?? timeout.signal,
    })
    const body = await response.json()
    if (!response.ok) {
      const issues = body.error?.details?.issues
        ?.map((issue: { path: string; message: string }) => `${issue.path}: ${issue.message}`)
        .join(' · ')
      throw new ApiError(
        response.status,
        issues || body.error?.message || `Request failed (${response.status}).`,
        body.error?.code,
      )
    }
    return body as T
  } catch (error) {
    if (error instanceof ApiError) throw error
    throw new Error('Could not confirm the request. Check your connection and try again.')
  } finally {
    clearTimeout(timer)
  }
}

function post<T>(path: string, body?: unknown, headers?: HeadersInit) {
  return request<T>(path, {
    method: 'POST',
    ...(body === undefined
      ? {}
      : {
          body: JSON.stringify(body),
          headers: { 'Content-Type': 'application/json', ...headers },
        }),
  })
}

export const api = {
  jobs: (query: URLSearchParams, signal?: AbortSignal) =>
    request<JobPage>(`/jobs?${query}`, { signal }),
  job: (id: string) => request<Job>(`/jobs/${id}`),
  submit: (body: Submission, key: string) => post<Job>('/jobs', body, { 'Idempotency-Key': key }),
  cancel: (id: string) => post<Job>(`/jobs/${id}/cancel`),
  retry: (job: Job) =>
    post<Job>(`/jobs/${job.id}/retry`, { expected_retry_cycle: job.retry_cycle }),
  workload: (body: Workload) => post<WorkloadResult>('/workloads', body),
}
