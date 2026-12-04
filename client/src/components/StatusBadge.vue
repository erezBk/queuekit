<script setup lang="ts">
import type { JobStatus } from '../types'
defineProps<{ status: JobStatus }>()
</script>
<template>
  <span class="status-badge" :class="`status-${status}`"
    ><span class="size-1.5 rounded-full bg-current" />{{ status }}</span
  >
</template>
