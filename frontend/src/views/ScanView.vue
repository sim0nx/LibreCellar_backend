<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import type { Wine } from '@/api/types'
import BarcodeScanner from '@/components/BarcodeScanner.vue'
import SharedBadge from '@/components/SharedBadge.vue'
import WineFormDialog from '@/components/WineFormDialog.vue'
import WinePicture from '@/components/WinePicture.vue'
import { useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'
import { winesWithBarcode } from '@/utils/barcode'

/** Scan a bottle to see where it belongs and tick it off, or to add it when it is new. */
const cellar = useCellarStore()
const notify = useNotifyStore()

onMounted(() => cellar.ensureLoaded())

const barcode = ref('')
const typed = ref('')
const formOpen = ref(false)
const busyId = ref<string | null>(null)

const matches = computed(() => winesWithBarcode(cellar.wines, barcode.value))

function place(w: Wine): string {
  const rack = w.location_id ? cellar.racksById.get(w.location_id) : undefined
  return rack ? [rack.name, w.slot_label].filter(Boolean).join(' · ') : 'Not in a rack'
}

async function change(w: Wine, kind: 'tickOff' | 'addBottle') {
  busyId.value = w.id
  const ok = await cellar[kind](w.id)
  busyId.value = null
  if (ok)
    notify.info(
      kind === 'tickOff' ? `Ticked off a bottle of ${w.name}` : `Added a bottle of ${w.name}`,
    )
}

function scanAgain() {
  barcode.value = ''
  typed.value = ''
}
</script>

<template>
  <v-container class="pa-4" style="max-width: 640px">
    <template v-if="!barcode">
      <BarcodeScanner @scanned="(code) => (barcode = code)" />
      <p class="text-body-2 text-medium-emphasis text-center my-3">
        Hold the bottle's barcode inside the frame.
      </p>
      <v-form class="d-flex ga-2" @submit.prevent="barcode = typed.trim()">
        <v-text-field
          v-model="typed"
          label="Or type the barcode"
          prepend-inner-icon="mdi-barcode"
          inputmode="numeric"
          autocomplete="off"
          hide-details
        />
        <v-btn type="submit" height="48" variant="tonal" :disabled="!typed.trim()">Find</v-btn>
      </v-form>
    </template>

    <template v-else>
      <div class="d-flex align-center mb-3">
        <v-icon icon="mdi-barcode" class="mr-2" />
        <span class="text-body-1 flex-grow-1">{{ barcode }}</span>
        <v-btn variant="tonal" color="primary" prepend-icon="mdi-barcode-scan" @click="scanAgain">
          Scan next
        </v-btn>
      </div>

      <v-progress-linear v-if="!matches.length && cellar.loading" indeterminate color="primary" />
      <v-empty-state
        v-else-if="!matches.length"
        icon="mdi-bottle-wine-outline"
        title="Not in your cellar yet"
        text="No wine has this barcode."
        action-text="Add this wine"
        @click:action="formOpen = true"
      />
      <template v-else>
        <v-card v-for="w in matches" :key="w.id" variant="outlined" class="mb-3">
          <div class="d-flex pa-3 ga-3">
            <WinePicture
              :photo-url="w.photo_url"
              :wine-type="w.wine_type"
              :height="96"
              style="width: 72px; flex: none"
            />
            <div class="flex-grow-1" style="min-width: 0">
              <div class="text-subtitle-1 font-weight-bold">{{ w.name }}</div>
              <div class="text-body-2 text-medium-emphasis">
                {{ [w.vintage, w.producer].filter(Boolean).join(' · ') }}
                <SharedBadge :entry="w" icon-only />
              </div>
              <div class="text-body-2 mt-1">
                <v-icon icon="mdi-map-marker-outline" size="small" /> {{ place(w) }}
              </div>
              <div class="text-body-2" :class="{ 'text-error': w.quantity <= 0 }">
                <v-icon icon="mdi-bottle-wine-outline" size="small" />
                {{ w.quantity }} {{ w.quantity === 1 ? 'bottle' : 'bottles' }} in stock
              </div>
            </div>
          </div>
          <v-card-actions class="flex-wrap">
            <template v-if="w.access !== 'read'">
              <v-btn
                color="primary"
                variant="flat"
                prepend-icon="mdi-minus"
                :disabled="w.quantity <= 0"
                :loading="busyId === w.id"
                @click="change(w, 'tickOff')"
                >Tick off</v-btn
              >
              <v-btn
                variant="tonal"
                prepend-icon="mdi-plus"
                :disabled="busyId === w.id"
                @click="change(w, 'addBottle')"
                >Add bottle</v-btn
              >
            </template>
            <v-spacer />
            <v-btn :to="`/wines/${w.id}`">Details</v-btn>
          </v-card-actions>
        </v-card>
        <v-btn variant="text" prepend-icon="mdi-plus" @click="formOpen = true">
          Add another vintage with this barcode
        </v-btn>
      </template>
    </template>

    <WineFormDialog v-model="formOpen" :barcode="barcode" />
  </v-container>
</template>
