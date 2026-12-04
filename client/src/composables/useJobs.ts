import { onMounted, onUnmounted, ref, watch } from 'vue'
import { api } from '../api'
import type { Job, JobPage } from '../types'

export function useJobs() {
  const page = ref<JobPage | null>(null)
  const loading = ref(false)
  const error = ref('')
  const status = ref('')
  const type = ref('')
  const offset = ref(0)
  const interval = ref(5)
  const updated = ref<Date | null>(null)
  let timer: ReturnType<typeof setTimeout> | undefined
  let pending: AbortController | undefined
  let generation = 0
  let disposed = false

  async function refresh() {
    clearTimeout(timer)
    pending?.abort()
    const controller = new AbortController()
    pending = controller
    const current = ++generation
    loading.value = true
    const query = new URLSearchParams({ limit: '10', offset: String(offset.value) })
    if (status.value) query.set('status', status.value)
    if (type.value) query.set('type', type.value)
    const timeout = setTimeout(() => controller.abort(), 15_000)
    try {
      const result = await api.jobs(query, controller.signal)
      if (current !== generation || disposed) return
      page.value = result
      updated.value = new Date()
      error.value = ''
    } catch (cause) {
      if (current === generation && !disposed) error.value = (cause as Error).message
    } finally {
      clearTimeout(timeout)
      if (current === generation && !disposed) {
        loading.value = false
        if (interval.value) timer = setTimeout(refresh, interval.value * 1000)
      }
    }
  }

  function updateJob(job: Job) {
    if (page.value)
      page.value.items = page.value.items.map((current) => (current.id === job.id ? job : current))
  }

  watch([status, type], () => {
    offset.value = 0
    void refresh()
  })
  watch(offset, () => {
    void refresh()
  })
  watch(interval, () => {
    clearTimeout(timer)
    if (interval.value) void refresh()
  })
  onMounted(refresh)
  onUnmounted(() => {
    disposed = true
    generation++
    pending?.abort()
    clearTimeout(timer)
  })
  return { page, loading, error, status, type, offset, interval, updated, refresh, updateJob }
}
