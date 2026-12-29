<script setup lang="ts">
import { ref } from 'vue'

import { imagesApi } from '@/api'
import type { WineType } from '@/api/types'
import { useNotifyStore } from '@/stores/notify'
import WinePicture from './WinePicture.vue'

/** One picture of a wine: take it with the camera or choose a file. It is uploaded right away. */
defineProps<{ label: string; wineType: WineType }>()
const photo = defineModel<string | null>({ required: true })
const uploading = defineModel<boolean>('uploading', { default: false })

const notify = useNotifyStore()
const cameraInput = ref<HTMLInputElement | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
// Only phones and tablets open the camera for `capture`; elsewhere both buttons would do the same
const hasCameraApp = window.matchMedia('(pointer: coarse)').matches

async function onPicked(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  // Choosing the same file again must count as a change
  input.value = ''
  if (!file) return
  uploading.value = true
  try {
    photo.value = (await imagesApi.upload(file)).filename
  } catch (err) {
    notify.error(err, 'Uploading the picture failed')
  } finally {
    uploading.value = false
  }
}
</script>

<template>
  <div>
    <div class="text-body-2 text-medium-emphasis mb-1">{{ label }}</div>
    <WinePicture :photo-url="photo" :wine-type="wineType" :height="150" />
    <v-progress-linear v-if="uploading" indeterminate color="primary" />
    <div class="d-flex flex-wrap ga-2 mt-2">
      <v-btn
        v-if="hasCameraApp"
        size="small"
        variant="tonal"
        prepend-icon="mdi-camera"
        :disabled="uploading"
        @click="cameraInput?.click()"
        >Take photo</v-btn
      >
      <v-btn
        size="small"
        variant="tonal"
        prepend-icon="mdi-image-outline"
        :disabled="uploading"
        @click="fileInput?.click()"
        >Choose picture</v-btn
      >
      <v-btn v-if="photo" size="small" variant="text" @click="photo = null">Remove</v-btn>
    </div>
    <input
      ref="cameraInput"
      type="file"
      accept="image/*"
      capture="environment"
      hidden
      :aria-label="`${label}: take photo`"
      @change="onPicked"
    />
    <input
      ref="fileInput"
      type="file"
      accept="image/*"
      hidden
      :aria-label="`${label}: choose picture`"
      @change="onPicked"
    />
  </div>
</template>
