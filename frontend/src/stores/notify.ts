import { ref } from 'vue'
import { defineStore } from 'pinia'

import { ApiError } from '@/api/client'

export interface Notice {
  text: string
  color?: string
}

export const useNotifyStore = defineStore('notify', () => {
  const queue = ref<Notice[]>([])

  function info(text: string) {
    queue.value.push({ text, color: 'success' })
  }

  function error(err: unknown, prefix?: string) {
    const message =
      err instanceof ApiError ? err.message : err instanceof Error ? err.message : String(err)
    queue.value.push({ text: prefix ? `${prefix}: ${message}` : message, color: 'error' })
  }

  return { queue, info, error }
})
