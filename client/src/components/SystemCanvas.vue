<script setup lang="ts">
import { Server, Database, Layers, Cpu, Send, Radio, CircleAlert } from '@lucide/vue'
import type { Health } from '../types'
import { statuses } from '../types'
import { computed, onMounted, onBeforeUnmount, ref, useId } from 'vue'
const props = defineProps<{ health: Health | null; connection: string; stale: boolean }>()
const workers = computed(() => props.health?.workers.fresh)
const workerTotal = computed(() =>
  workers.value ? workers.value.idle + workers.value.busy + workers.value.draining : null,
)
const time = computed(() =>
  props.health
    ? new Date(props.health.checked_at).toLocaleTimeString()
    : 'Waiting for first snapshot',
)
const value = (n: number | null | undefined) => (n == null ? '—' : n.toLocaleString())
const topology = ref<HTMLElement | null>(null)
const connections = ref<{ name: string; path: string; twoWay?: boolean }[]>([])
const arrowId = `system-arrow-${useId()}`
let observer: ResizeObserver | undefined

function measureConnections() {
  const root = topology.value
  if (!root) return
  const bounds = root.getBoundingClientRect()
  const box = (name: string) => {
    const rect = root.querySelector<HTMLElement>(`[data-part="${name}"]`)!.getBoundingClientRect()
    return {
      left: rect.left - bounds.left,
      right: rect.right - bounds.left,
      top: rect.top - bounds.top,
      bottom: rect.bottom - bounds.top,
      x: rect.left - bounds.left + rect.width / 2,
      y: rect.top - bounds.top + rect.height / 2,
    }
  }
  const api = box('api'),
    outbox = box('outbox'),
    broker = box('broker')
  const workers = box('workers'),
    database = box('database')
  const desktop = broker.left > api.right
  const between = (a: ReturnType<typeof box>, b: ReturnType<typeof box>) =>
    desktop ? `M ${a.right} ${a.y} H ${b.left - 3}` : `M ${a.x} ${a.bottom} V ${b.top - 3}`
  const lane = (api.bottom + database.top) / 2
  connections.value = [
    { name: 'API service to transactional outbox: persist intent', path: between(api, outbox) },
    { name: 'Transactional outbox to RabbitMQ: publish', path: between(outbox, broker) },
    {
      name: 'Worker pool to RabbitMQ: consume queue',
      path: `M ${workers.x} ${workers.top} V ${broker.bottom + 3}`,
    },
    {
      name: 'API service reads and writes PostgreSQL',
      path: desktop
        ? `M ${api.x} ${api.bottom + 3} V ${database.top - 3}`
        : `M ${api.left + 12} ${api.bottom + 3} H 8 V ${database.top - 3} H ${database.left + 12}`,
      twoWay: true,
    },
    {
      name: 'Transactional outbox reads and updates PostgreSQL',
      path: desktop
        ? `M ${outbox.x} ${outbox.bottom + 3} V ${lane} H ${database.right - 24} V ${database.top - 3}`
        : `M ${outbox.right - 12} ${outbox.bottom + 3} H ${bounds.width - 8} V ${database.top - 3} H ${database.right - 12}`,
      twoWay: true,
    },
    {
      name: 'Worker pool reads and updates PostgreSQL',
      path: desktop
        ? `M ${workers.left - 3} ${workers.y} H ${database.right + 3}`
        : `M ${workers.x} ${workers.bottom + 3} V ${database.top - 3}`,
      twoWay: true,
    },
  ]
}
onMounted(() => {
  observer = new ResizeObserver(measureConnections)
  observer.observe(topology.value!)
  topology.value!.querySelectorAll('article').forEach((node) => observer!.observe(node))
})
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <section class="system-canvas" aria-label="Live system visualization">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div class="flex items-center gap-2.5">
        <span class="live-dot" :class="stale ? 'bg-amber-500' : 'bg-emerald-500'" />
        <h2 class="text-sm font-semibold">Live system</h2>
        <span class="text-xs text-muted">/ infrastructure</span>
      </div>
      <span class="stream-badge"
        ><Radio :size="13" />{{
          stale
            ? connection === 'connecting'
              ? 'Connecting'
              : 'Reconnecting · stale'
            : 'Health stream · SSE'
        }}</span
      >
    </div>

    <div ref="topology" class="topology">
      <svg
        class="topology-lines"
        role="img"
        aria-label="System connections: API persists outbox intents, outbox publishes to RabbitMQ, workers consume RabbitMQ; API, outbox and workers access PostgreSQL"
      >
        <defs>
          <marker
            :id="arrowId"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 1 1 L 9 5 L 1 9" fill="none" stroke="currentColor" stroke-width="1.5" />
          </marker>
        </defs>
        <path
          v-for="connection in connections"
          :key="connection.name"
          :d="connection.path"
          fill="none"
          stroke="currentColor"
          stroke-width="1.5"
          :marker-end="`url(#${arrowId})`"
          :marker-start="connection.twoWay ? `url(#${arrowId})` : undefined"
        >
          <title>{{ connection.name }}</title>
        </path>
      </svg>
      <article data-part="api" class="system-node">
        <div class="node-title">
          <span class="node-icon"><Server :size="19" /></span>
          <div>
            <h3>API service</h3>
            <p>FastAPI</p>
          </div>
        </div>
        <p
          class="mt-5 text-xl font-semibold capitalize"
          :class="health?.status === 'healthy' ? 'text-success' : 'text-warning'"
        >
          {{ health?.status ?? 'Connecting…' }}
        </p>
        <p class="mt-1 text-xs text-muted">Accepts and persists jobs</p>
        <div class="node-footer">
          <span>Health snapshot</span><span class="tabular-nums">{{ time }}</span>
        </div>
      </article>
      <article data-part="outbox" class="system-node flex flex-col">
        <div class="node-title">
          <span class="node-icon"><Send :size="19" /></span>
          <div>
            <h3>Transactional outbox</h3>
            <p>Reliable publication</p>
          </div>
        </div>
        <p class="mt-5">
          <strong class="metric">{{ value(health?.outbox.outstanding_intents) }}</strong><span
            class="ml-2 text-xs text-muted"
            >outstanding intents</span
          >
        </p>
        <p class="mt-2 text-xs text-muted">PostgreSQL <span class="px-1">→</span> RabbitMQ</p>
        <div class="node-footer mt-auto pt-4">
          <span>Stored before publication</span><span class="text-brand">Durable</span>
        </div>
        <p v-if="health?.outbox.reason" class="diagnostic">
          {{ health.outbox.reason.replaceAll('_', ' ') }}
        </p>
      </article>
      <article data-part="broker" class="system-node">
        <div class="node-title">
          <span class="node-icon"><Layers :size="19" /></span>
          <div>
            <h3>RabbitMQ</h3>
            <p>Durable work queue</p>
          </div>
          <span class="ml-auto dependency" :class="health?.dependencies.broker.status">{{
            health?.dependencies.broker.status ?? 'unknown'
          }}</span>
        </div>
        <p class="mt-5">
          <strong class="metric">{{ value(health?.queue.ready_messages) }}</strong><span
            class="ml-2 text-xs text-muted"
            >ready messages</span
          >
        </p>
        <p class="mt-1 text-xs text-muted">Copies awaiting delivery</p>
        <div class="node-footer"><span>Priority levels</span><span>1 → 3</span></div>
        <p v-if="health?.queue.reason" class="diagnostic">
          {{ health.queue.reason.replaceAll('_', ' ') }}
        </p>
      </article>
      <article data-part="workers" class="system-node">
        <div class="node-title">
          <span class="node-icon"><Cpu :size="19" /></span>
          <div>
            <h3>Worker pool</h3>
            <p>Independent processes</p>
          </div>
        </div>
        <p class="mt-5">
          <strong class="metric">{{ value(workerTotal) }}</strong><span
            class="ml-2 text-xs text-muted"
            >fresh workers</span
          >
        </p>
        <div class="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-xs">
          <span
            ><b>{{ value(workers?.busy) }}</b> busy</span
          ><span
            ><b>{{ value(workers?.idle) }}</b> idle</span
          ><span
            ><b>{{ value(workers?.draining) }}</b> draining</span
          >
        </div>
        <div class="node-footer"><span>Aggregate presence</span><span>Recent heartbeats</span></div>
        <p v-if="health?.workers.reason" class="diagnostic">
          {{ health.workers.reason.replaceAll('_', ' ') }}
        </p>
      </article>
      <article data-part="database" class="system-node">
        <div class="flex items-center justify-between gap-2">
          <div class="node-title">
            <span class="node-icon"><Database :size="19" /></span>
            <div>
              <h3>PostgreSQL</h3>
              <p>Source of truth</p>
            </div>
          </div>
          <span class="dependency" :class="health?.dependencies.database.status">{{
            health?.dependencies.database.status ?? 'unknown'
          }}</span>
        </div>
        <div class="mt-5 grid grid-cols-3 gap-x-3 gap-y-5">
          <div v-for="status in statuses" :key="status">
            <strong class="block text-xl font-semibold tabular-nums">{{
              value(health?.jobs.counts?.[status])
            }}</strong><span class="mt-1 flex items-center gap-1.5 text-xs capitalize text-muted"
              ><span class="size-1.5 rounded-full" :class="`count-${status}`" />{{ status }}</span
            >
          </div>
        </div>
        <div class="node-footer"><span>API writes · workers read / update</span><span>↔</span></div>
        <p v-if="health?.jobs.reason" class="diagnostic">
          {{ health.jobs.reason.replaceAll('_', ' ') }}
        </p>
      </article>
    </div>
    <div class="mt-4 flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
      <span>Independent observations · queue copies may differ from logical jobs</span
      ><span>{{
        stale ? 'Last received snapshot · values may be outdated' : 'Live observations'
      }}</span>
    </div>
    <div
      v-if="health?.reasons.length"
      class="mt-4 flex items-start gap-2 rounded-lg bg-warning-soft p-3 text-xs text-warning"
      role="status"
    >
      <CircleAlert :size="15" class="shrink-0" />{{
        health.reasons.map((reason) => reason.replaceAll('_', ' ')).join(' · ')
      }}
    </div>
  </section>
</template>
