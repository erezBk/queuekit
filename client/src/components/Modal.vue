<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { X } from '@lucide/vue'
defineProps<{ title: string }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
onMounted(() => dialog.value?.showModal())
</script>

<template>
  <dialog
    ref="dialog"
    class="modal"
    aria-labelledby="modal-heading"
    @close="emit('close')"
    @click="$event.target === dialog && dialog?.close()"
  >
    <div class="flex items-center justify-between gap-4 border-b border-line px-6 py-5">
      <h2 id="modal-heading" class="text-lg font-semibold tracking-tight">{{ title }}</h2>
      <button class="icon-button" aria-label="Close dialog" @click="dialog?.close()">
        <X :size="18" />
      </button>
    </div>
    <div class="p-6"><slot /></div>
  </dialog>
</template>
