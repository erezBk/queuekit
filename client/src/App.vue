<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Layers,
  Plus,
  RefreshCw,
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  X,
  CircleCheck,
  LayoutDashboard,
  Activity,
  LoaderCircle,
  Sun,
  Moon,
} from '@lucide/vue'
import SystemCanvas from './components/SystemCanvas.vue'
import StatusBadge from './components/StatusBadge.vue'
import SubmitWork from './components/SubmitWork.vue'
import Modal from './components/Modal.vue'
import { useHealth } from './composables/useHealth'
import { useJobs } from './composables/useJobs'
import { useTheme } from './composables/useTheme'
import { api, ApiError } from './api'
import { jobTypes, statuses, type Job } from './types'

const { health, connection, stale } = useHealth()
const { theme, toggleTheme } = useTheme()
const { page, loading, error, status, type, offset, interval, updated, refresh, updateJob } =
  useJobs()
const submitOpen = ref(false)
const inspected = ref<Job | null>(null)
const inspectLoading = ref(false)
const inspectError = ref('')
const notice = ref('')
const actionError = ref('')
const actionBusy = ref<string | null>(null)
const retryCycles = new Map<string, number>()
const timestamp = (value: string | null) => (value ? new Date(value).toLocaleString() : '—')
const total = computed(() =>
  health.value?.jobs.counts
    ? Object.values(health.value.jobs.counts).reduce((a, b) => a + b, 0)
    : null,
)
let inspectGeneration = 0

async function inspect(job: Job) {
  const generation = ++inspectGeneration
  inspected.value = job
  inspectLoading.value = true
  inspectError.value = ''
  try {
    const fresh = await api.job(job.id)
    if (generation === inspectGeneration) inspected.value = fresh
  } catch (cause) {
    if (generation === inspectGeneration) inspectError.value = (cause as Error).message
  } finally {
    if (generation === inspectGeneration) inspectLoading.value = false
  }
}
function closeInspect() {
  inspectGeneration++
  inspected.value = null
  inspectLoading.value = false
}
watch(page, (current) => {
  const fresh = current?.items.find((job) => job.id === inspected.value?.id)
  if (fresh) inspected.value = fresh
})
async function action(job: Job, command: 'cancel' | 'retry') {
  if (actionBusy.value) return
  actionBusy.value = job.id
  actionError.value = ''
  try {
    if (command === 'retry' && !retryCycles.has(job.id)) retryCycles.set(job.id, job.retry_cycle)
    const fresh =
      command === 'cancel'
        ? await api.cancel(job.id)
        : await api.retry({ ...job, retry_cycle: retryCycles.get(job.id)! })
    retryCycles.delete(job.id)
    updateJob(fresh)
    if (inspected.value?.id === fresh.id) inspected.value = fresh
    notice.value =
      command === 'cancel'
        ? `Job ${job.id.slice(0, 8)} cancelled`
        : `Job ${job.id.slice(0, 8)} queued for retry`
  } catch (cause) {
    actionError.value = (cause as Error).message
    if (cause instanceof ApiError && cause.status < 500) retryCycles.delete(job.id)
  } finally {
    actionBusy.value = null
    void refresh()
  }
}
function submitted(message: string) {
  notice.value = message
  offset.value = 0
  void refresh()
}
</script>

<template>
  <div class="min-h-screen bg-page">
    <header class="app-header">
      <div
        class="mx-auto flex max-w-[1320px] flex-wrap items-center justify-between gap-3 px-5 py-4 sm:px-9"
      >
        <div class="flex items-center gap-4 sm:gap-6">
          <a
            href="/"
            class="flex items-center gap-2.5 text-lg font-bold tracking-tight"
            aria-label="QueueKit dashboard"
            ><span class="brand-mark"><Layers :size="20" /></span>queuekit<span class="text-brand"
              >.</span
            ></a
          ><span class="h-5 border-l border-line" /><span
            class="flex items-center gap-2 text-sm text-muted"
            ><LayoutDashboard :size="15" />Admin dashboard</span
          >
        </div>
        <div class="flex items-center gap-2 text-xs text-muted">
          <button
            class="icon-button mr-2"
            :aria-label="theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'"
            :title="theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'"
            @click="toggleTheme"
          >
            <Sun v-if="theme === 'dark'" :size="17" /><Moon v-else :size="17" />
          </button>
          <span
            class="size-1.5 rounded-full"
            :class="stale ? 'bg-amber-500' : 'bg-emerald-500'"
          />{{ stale ? 'Connecting to system' : 'Connected to system'
          }}<span
            class="ml-3 rounded-md border border-line px-2 py-1 text-[10px] font-medium uppercase tracking-widest"
            >Local</span
          >
        </div>
      </div>
    </header>
    <main class="mx-auto max-w-[1320px] space-y-7 px-5 py-8 sm:px-9 sm:py-10">
      <div class="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div
            class="mb-2 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[.16em] text-muted"
          >
            <Activity :size="13" />Control room
          </div>
          <h1 class="text-3xl font-semibold tracking-[-.035em]">System overview</h1>
          <p class="mt-2 text-sm text-muted">Your queue, workers, and jobs. One clear picture.</p>
        </div>
        <button class="button-primary" @click="submitOpen = true">
          <Plus :size="17" />New job
        </button>
      </div>

      <div
        v-if="notice"
        class="flex items-center justify-between gap-3 rounded-xl border border-success-border bg-success-soft p-3.5 text-sm text-success"
        role="status"
      >
        <span class="flex items-center gap-2"><CircleCheck :size="17" />{{ notice }}</span
        ><button class="icon-button" aria-label="Dismiss notification" @click="notice = ''">
          <X :size="16" />
        </button>
      </div>
      <SystemCanvas :health="health" :connection="connection" :stale="stale" />

      <section class="jobs-panel" aria-labelledby="jobs-title">
        <div class="flex flex-wrap items-center justify-between gap-4 px-5 pt-5 sm:px-6">
          <div class="flex items-center gap-2.5">
            <h2 id="jobs-title" class="text-base font-semibold">Jobs</h2>
            <span class="rounded-md bg-surface-alt px-2 py-0.5 text-xs tabular-nums text-muted"
              >{{ total ?? '—' }} total</span
            >
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <label class="flex items-center gap-2 text-xs text-muted"
              >Poll every<select
                v-model.number="interval"
                class="compact-select"
                aria-label="Polling interval"
              >
                <option :value="2">2 seconds</option>
                <option :value="5">5 seconds</option>
                <option :value="10">10 seconds</option>
                <option :value="30">30 seconds</option>
                <option :value="0">Paused</option>
              </select></label
            ><button
              class="icon-button"
              aria-label="Refresh jobs"
              :disabled="loading"
              @click="refresh"
            >
              <RefreshCw :size="16" :class="{ 'animate-spin': loading }" />
            </button>
          </div>
        </div>
        <div class="flex flex-wrap items-center justify-between gap-3 px-5 py-4 sm:px-6">
          <div class="flex flex-wrap gap-2">
            <label class="sr-only" for="status-filter">Filter by status</label
            ><select id="status-filter" v-model="status" class="compact-select">
              <option value="">All statuses</option>
              <option v-for="s in statuses" :key="s" :value="s">{{ s }}</option></select
            ><label class="sr-only" for="type-filter">Filter by type</label
            ><select id="type-filter" v-model="type" class="compact-select">
              <option value="">All types</option>
              <option v-for="kind in jobTypes" :key="kind" :value="kind">{{ kind }}</option>
            </select>
          </div>
          <span class="text-xs text-muted">Latest submissions first</span>
        </div>
        <div
          v-if="error || actionError"
          role="alert"
          class="mx-5 mb-4 rounded-lg bg-danger-soft p-3 text-sm text-danger"
        >
          {{ actionError || error
          }}<span v-if="error && page" class="block text-xs"
            >Showing the last successful list; it may be outdated.</span
          >
        </div>
        <div class="overflow-x-auto">
          <table class="jobs-table">
            <thead>
              <tr>
                <th>Job</th>
                <th>Type</th>
                <th>Status</th>
                <th>Priority</th>
                <th>Attempts</th>
                <th>Progress</th>
                <th><span class="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="job in page?.items" :key="job.id">
                <td>
                  <span class="font-mono text-xs">{{ job.id.slice(0, 8) }}</span><span
                    class="mt-1 block text-[11px] text-muted"
                    >{{ new Date(job.created_at).toLocaleTimeString() }}</span
                  >
                </td>
                <td class="capitalize">{{ job.type }}</td>
                <td><StatusBadge :status="job.status" /></td>
                <td>
                  <span class="priority-mark" :class="`priority-${job.priority}`"
                    ><i v-for="n in 3" :key="n" :class="{ active: n <= job.priority }" /></span
                  ><span class="ml-2 text-xs text-muted">{{
                    ['', 'Normal', 'Elevated', 'Urgent'][job.priority]
                  }}</span>
                </td>
                <td class="tabular-nums">
                  {{ job.attempts }} <span class="text-muted">/ {{ job.max_attempts }}</span>
                </td>
                <td>
                  <div v-if="job.progress" class="flex items-center gap-2">
                    <div
                      class="h-1.5 w-14 overflow-hidden rounded-full bg-track"
                      role="progressbar"
                      :aria-valuenow="job.progress.percent"
                      aria-valuemin="0"
                      aria-valuemax="100"
                      aria-label="Batch progress"
                    >
                      <div
                        class="h-full rounded-full bg-brand transition-[width] motion-reduce:transition-none"
                        :style="{ width: `${job.progress.percent}%` }"
                      />
                    </div>
                    <span class="text-xs tabular-nums">{{ job.progress.percent }}%</span>
                  </div>
                  <span v-else class="text-muted">—</span>
                </td>
                <td>
                  <div class="flex items-center justify-end gap-2">
                    <button
                      class="table-action"
                      :aria-label="`Inspect job ${job.id.slice(0, 8)}`"
                      @click="inspect(job)"
                    >
                      Inspect<ArrowUpRight :size="13" /></button
                    ><button
                      v-if="['pending', 'scheduled'].includes(job.status)"
                      class="table-action text-danger"
                      :disabled="!!actionBusy"
                      @click="action(job, 'cancel')"
                    >
                      {{ actionBusy === job.id ? 'Working…' : 'Cancel' }}</button
                    ><button
                      v-if="job.status === 'failed'"
                      class="table-action"
                      :disabled="!!actionBusy"
                      @click="action(job, 'retry')"
                    >
                      {{ actionBusy === job.id ? 'Working…' : 'Retry' }}
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div
          v-if="!page?.items.length"
          class="flex flex-col items-center gap-2 px-6 py-14 text-center"
        >
          <LoaderCircle v-if="loading" :size="24" class="animate-spin text-brand" /><Layers
            v-else
            :size="26"
            class="text-faint"
          />
          <h3 class="mt-1 text-sm font-medium">
            {{ loading ? 'Loading jobs…' : error ? 'Jobs unavailable' : 'No jobs here yet' }}
          </h3>
          <p class="max-w-sm text-xs text-muted">
            {{
              error
                ? 'Check the API connection and refresh.'
                : status || type
                  ? 'Try a different filter, or submit a new job.'
                  : 'Submit a single job or a test workload to see the system in action.'
            }}
          </p>
        </div>
        <div
          class="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-3.5 text-xs text-muted sm:px-6"
        >
          <span
            >{{ interval ? `Auto-refresh every ${interval}s` : 'Polling paused'
            }}<span class="mx-2">·</span
            >{{ updated ? `Updated ${updated.toLocaleTimeString()}` : 'Waiting for jobs' }}</span
          >
          <div class="flex items-center gap-3">
            <span v-if="page?.items.length">{{ offset + 1 }}–{{ offset + page.items.length }}</span
            ><button
              class="icon-button"
              aria-label="Previous page"
              :disabled="offset === 0 || loading"
              @click="offset = Math.max(0, offset - 10)"
            >
              <ChevronLeft :size="16" /></button
            ><button
              class="icon-button"
              aria-label="Next page"
              :disabled="page?.next_offset == null || loading"
              @click="offset = page?.next_offset ?? offset"
            >
              <ChevronRight :size="16" />
            </button>
          </div>
        </div>
      </section>
      <footer class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
        <span class="flex items-center gap-1.5"
          ><Layers :size="12" />QueueKit · Background job infrastructure</span
        ><span>Mock actions. Real persistence, scheduling, and recovery.</span>
      </footer>
    </main>

    <SubmitWork :open="submitOpen" @close="submitOpen = false" @submitted="submitted" />
    <Modal v-if="inspected" :title="`Job ${inspected.id.slice(0, 8)}`" @close="closeInspect">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <StatusBadge :status="inspected.status" /><span class="text-xs text-muted"
          >{{ inspected.type }} · priority {{ inspected.priority }}</span
        >
      </div>
      <p class="mt-3 break-all font-mono text-[11px] text-muted">{{ inspected.id }}</p>
      <p v-if="inspectLoading" class="mt-3 text-xs text-muted">Refreshing job…</p>
      <p v-if="inspectError" role="alert" class="mt-3 text-sm text-danger">{{ inspectError }}</p>
      <dl class="mt-5 grid grid-cols-2 gap-4 rounded-xl bg-surface-alt p-4 text-xs">
        <div>
          <dt class="text-muted">Attempts / cycle</dt>
          <dd class="mt-1">
            {{ inspected.attempts }} / {{ inspected.max_attempts }} · cycle
            {{ inspected.retry_cycle }}
          </dd>
        </div>
        <div>
          <dt class="text-muted">Created</dt>
          <dd class="mt-1">{{ timestamp(inspected.created_at) }}</dd>
        </div>
        <div>
          <dt class="text-muted">Eligible from</dt>
          <dd class="mt-1">{{ timestamp(inspected.available_at) }}</dd>
        </div>
        <div>
          <dt class="text-muted">Started</dt>
          <dd class="mt-1">{{ timestamp(inspected.started_at) }}</dd>
        </div>
        <div>
          <dt class="text-muted">Finished</dt>
          <dd class="mt-1">{{ timestamp(inspected.finished_at) }}</dd>
        </div>
        <div>
          <dt class="text-muted">Batch progress</dt>
          <dd class="mt-1">{{ inspected.progress ? `${inspected.progress.percent}%` : '—' }}</dd>
        </div>
      </dl>
      <div v-for="field in ['payload', 'result', 'error'] as const" :key="field" class="mt-5">
        <h3 class="mb-2 text-xs font-semibold capitalize">{{ field }}</h3>
        <pre class="json-panel" :class="{ 'text-danger': field === 'error' && inspected.error }">{{
          JSON.stringify(inspected[field], null, 2)
        }}</pre>
      </div>
    </Modal>
  </div>
</template>
