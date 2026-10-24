<script setup lang="ts">
import { ref, watchEffect } from 'vue'

import type { WineType } from '@/api/types'
import { isUploadedPicture, pictureUrl } from '@/utils/images'
import { WINE_TYPE_COLORS } from '@/utils/labels'

const props = withDefaults(
  defineProps<{
    photoUrl?: string | null
    wineType: WineType
    height?: number | string
    iconSize?: number
  }>(),
  { photoUrl: null, height: 120, iconSize: 40 },
)

const src = ref<string | null>(null)

watchEffect(async () => {
  const photo = props.photoUrl
  src.value = null
  if (isUploadedPicture(photo)) src.value = await pictureUrl(photo)
})
</script>

<template>
  <v-img v-if="src" :src="src" :height="height" cover class="rounded" alt="Bottle picture" />
  <div
    v-else
    class="d-flex align-center justify-center rounded"
    :style="{
      height: typeof height === 'number' ? `${height}px` : height,
      background: `${WINE_TYPE_COLORS[wineType]}22`,
    }"
  >
    <v-icon icon="mdi-bottle-wine-outline" :size="iconSize" :color="WINE_TYPE_COLORS[wineType]" />
  </div>
</template>
