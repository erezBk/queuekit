import { computed, onMounted, onUnmounted, ref } from 'vue'
import type { Health } from '../types'

export function useHealth() {
  const health = ref<Health | null>(null)
  const connection = ref<'connecting' | 'live' | 'reconnecting'>('connecting')
  const lastReceived = ref(0)
  const now = ref(Date.now())
  const stale = computed(
    () =>
      !lastReceived.value || now.value - lastReceived.value > 12_000 || connection.value !== 'live',
  )
  let source: EventSource | undefined
  let clock: ReturnType<typeof setInterval>
  onMounted(() => {
    source = new EventSource('/api/health/stream')
    source.addEventListener('health', (event) => {
      try {
        const data = JSON.parse((event as MessageEvent).data) as Health
        if (!data.checked_at || !data.dependencies) throw new Error('Invalid health event')
        health.value = data
        lastReceived.value = Date.now()
        connection.value = 'live'
      } catch {
        connection.value = 'reconnecting'
      }
    })
    source.onerror = () => {
      connection.value = 'reconnecting'
    }
    clock = setInterval(() => {
      now.value = Date.now()
    }, 1000)
  })
  onUnmounted(() => {
    source?.close()
    clearInterval(clock)
  })
  return { health, connection, stale }
}
