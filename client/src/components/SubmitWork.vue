<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import {
  ArrowRight,
  Info,
  LoaderCircle,
  Mail,
  Webhook,
  FileChartColumn,
  ListChecks,
} from '@lucide/vue'
import Modal from './Modal.vue'
import { api, ApiError } from '../api'
import { jobTypes, samplePayloads, type JobType, type Submission, type Workload } from '../types'

defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: []; submitted: [message: string] }>()
const mode = ref<'single' | 'burst'>('single')
const type = ref<JobType>('email')
const priority = ref(1)
const scheduledAt = ref('')
const payload = ref(JSON.stringify(samplePayloads.email, null, 2))
const counts = reactive<Record<JobType, number>>({ email: 10, webhook: 0, report: 20, batch: 0 })
const total = computed(() => Object.values(counts).reduce((a, b) => a + Number(b), 0))
const validBurst = computed(
  () =>
    Object.values(counts).every((n) => Number.isInteger(n) && n >= 0) &&
    total.value > 0 &&
    total.value <= 100,
)
const busy = ref(false)
const error = ref('')
// Keep uncertain requests frozen across modal closes. Explicit retry reuses their identity.
const attempt = ref<
  { mode: 'single'; key: string; body: Submission } | { mode: 'burst'; body: Workload } | null
>(null)
const icons = { email: Mail, webhook: Webhook, report: FileChartColumn, batch: ListChecks }
watch(type, () => {
  payload.value = JSON.stringify(samplePayloads[type.value], null, 2)
})

function selectMode(value: 'single' | 'burst') {
  mode.value = value
  error.value = ''
}

async function submit() {
  if (busy.value) return
  error.value = ''
  try {
    if (!attempt.value) {
      if (mode.value === 'single') {
        const parsed = JSON.parse(payload.value)
        if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object')
          throw new Error('Payload must be a JSON object.')
        attempt.value = {
          mode: 'single',
          key: crypto.randomUUID(),
          body: {
            type: type.value,
            payload: parsed,
            priority: priority.value,
            scheduled_at: scheduledAt.value ? new Date(scheduledAt.value).toISOString() : null,
          },
        }
      } else {
        if (!validBurst.value)
          throw new Error('Choose whole, nonnegative counts totaling 1–100 jobs.')
        attempt.value = {
          mode: 'burst',
          body: {
            request_id: crypto.randomUUID(),
            counts: { ...counts },
            priority: priority.value,
          },
        }
      }
    }
    busy.value = true
    if (attempt.value.mode === 'single') {
      const job = await api.submit(attempt.value.body, attempt.value.key)
      emit('submitted', `Job ${job.id.slice(0, 8)} accepted · ${job.status}`)
    } else {
      const result = await api.workload(attempt.value.body)
      emit(
        'submitted',
        `${result.total} jobs ${result.replayed ? 'already accepted' : 'accepted'} · workload ${result.request_id.slice(0, 8)}`,
      )
    }
    attempt.value = null
    emit('close')
  } catch (cause) {
    error.value = (cause as Error).message
    if (cause instanceof SyntaxError || (cause instanceof ApiError && cause.status < 500))
      attempt.value = null
    if (!busy.value) attempt.value = null
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Modal v-if="open" title="Submit work" @close="emit('close')">
    <div class="segmented" aria-label="Submission mode">
      <button
        :aria-pressed="mode === 'single'"
        :disabled="busy || !!attempt"
        @click="selectMode('single')"
      >
        Single job
      </button>
      <button
        :aria-pressed="mode === 'burst'"
        :disabled="busy || !!attempt"
        @click="selectMode('burst')"
      >
        Test workload
      </button>
    </div>
    <form class="mt-6" @submit.prevent="submit">
      <fieldset :disabled="busy || !!attempt" class="space-y-5">
        <template v-if="mode === 'single'">
          <div class="grid gap-4 sm:grid-cols-2">
            <label class="field"
              >Job type<select v-model="type">
                <option v-for="kind in jobTypes" :key="kind" :value="kind">{{ kind }}</option>
              </select></label
            ><label class="field"
              >Priority<select v-model.number="priority">
                <option :value="1">1 · Normal</option>
                <option :value="2">2 · Elevated</option>
                <option :value="3">3 · Urgent</option>
              </select></label
            >
          </div>
          <label class="field"
            >Payload
            <textarea
              v-model="payload"
              rows="8"
              spellcheck="false"
              class="font-mono text-xs"
              required
            />
          </label>
          <label class="field"
            >Schedule <span class="font-normal text-muted">Optional · your local time</span
            ><input v-model="scheduledAt" type="datetime-local"
          /></label>
        </template>
        <template v-else>
          <div>
            <h3 class="font-semibold">Send a burst of jobs</h3>
            <p class="mt-2 text-sm leading-relaxed text-muted">
              Choose your mix. The server generates sample payloads and submits the jobs as quickly
              as possible. Watch the queue fill and workers process the backlog.
            </p>
          </div>
          <div
            class="rounded-xl border border-brand-border bg-brand-soft/70 p-3.5 text-xs leading-relaxed text-brand-text flex items-start gap-2.5"
          >
            <Info :size="16" class="mt-0.5 shrink-0" /><span
              >One burst through the normal submission flow. All actions are mocked. This
              demonstrates queue processing, rather than continuous load or HTTP capacity.</span
            >
          </div>
          <div class="grid grid-cols-2 gap-4">
            <label v-for="kind in jobTypes" :key="kind" class="field"
              ><span class="flex items-center gap-2"
                ><component :is="icons[kind]" :size="15" /><span class="capitalize"
                  >{{ kind }} jobs</span
                ></span
              ><input
                v-model.number="counts[kind]"
                type="number"
                min="0"
                max="100"
                step="1"
                required
            /></label>
          </div>
          <label class="field"
            >Priority for this workload<select v-model.number="priority">
              <option :value="1">1 · Normal</option>
              <option :value="2">2 · Elevated</option>
              <option :value="3">3 · Urgent</option>
            </select></label
          >
          <div
            class="flex items-center justify-between rounded-xl bg-surface-alt px-4 py-3 text-sm"
          >
            <span>Total jobs</span
            ><strong class="tabular-nums"
              >{{ total }} <span class="font-normal text-muted">/ 100</span></strong
            >
          </div>
        </template>
      </fieldset>
      <div v-if="error" role="alert" class="mt-5 rounded-lg bg-danger-soft p-3 text-sm text-danger">
        {{ error }}
        <p v-if="attempt" class="mt-2 text-xs">
          This request may have succeeded. Your input is locked; retrying uses the same request
          identity to prevent duplicates. Keep this page open until confirmed.
        </p>
      </div>
      <div class="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
        <span class="text-xs text-muted">{{
          mode === 'single' ? 'Mock actions · real queue' : 'All jobs accepted together · max 100'
        }}</span><button
          class="button-primary"
          :disabled="busy || (mode === 'burst' && !validBurst)"
          type="submit"
        >
          <LoaderCircle v-if="busy" :size="16" class="animate-spin" /><ArrowRight
            v-else
            :size="16"
          />{{
            busy
              ? 'Submitting…'
              : attempt
                ? 'Retry same request'
                : mode === 'single'
                  ? 'Submit job'
                  : 'Send burst'
          }}
        </button>
      </div>
    </form>
  </Modal>
</template>
