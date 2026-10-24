<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import ConfirmDialog from '@/components/ConfirmDialog.vue'
import SharedBadge from '@/components/SharedBadge.vue'
import WineFormDialog from '@/components/WineFormDialog.vue'
import WinePicture from '@/components/WinePicture.vue'
import { splitGrapes, useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'
import { formatDate, formatDecimal, formatPrice } from '@/utils/format'
import { PRICE_TIER_INFO, tierSymbol, WINE_TYPE_LABELS } from '@/utils/labels'

const props = defineProps<{ id: string }>()

const cellar = useCellarStore()
const notify = useNotifyStore()
const router = useRouter()

onMounted(() => cellar.ensureLoaded())

const wine = computed(() => cellar.winesById.get(props.id))
const rack = computed(() =>
  wine.value?.location_id ? cellar.racksById.get(wine.value.location_id) : undefined,
)
const readOnly = computed(() => wine.value?.access === 'read')

const editOpen = ref(false)
const deleteOpen = ref(false)
const busy = ref(false)
// Which picture is shown when the wine has a back label picture too
const showBack = ref(false)

const details = computed(() => {
  const w = wine.value
  if (!w) return []
  const rows: { label: string; value: string; icon: string }[] = []
  const add = (label: string, value: string | null | undefined, icon: string) => {
    if (value) rows.push({ label, value, icon })
  }
  add('Type', WINE_TYPE_LABELS[w.wine_type], 'mdi-glass-wine')
  add('Producer', w.producer, 'mdi-domain')
  add('Origin', [w.country, w.region].filter(Boolean).join(' · '), 'mdi-earth')
  add('Bottle size', w.size, 'mdi-bottle-wine-outline')
  add(
    'Alcohol',
    w.alcohol_percent != null ? `${formatDecimal(w.alcohol_percent)} %` : null,
    'mdi-percent',
  )
  if (w.purchase_price != null) {
    const tier = PRICE_TIER_INFO[w.price_tier]
    add(
      'Purchase price',
      `${formatPrice(w.purchase_price, w.currency)} · ${tier.label} (${tierSymbol(w.price_tier, w.currency)})`,
      'mdi-cash',
    )
  }
  add('Bought at', w.purchase_location, 'mdi-storefront-outline')
  add('Purchase date', w.purchase_date ? formatDate(w.purchase_date) : null, 'mdi-calendar')
  add('Barcode', w.barcode, 'mdi-barcode')
  const climate = rack.value
    ? [
        rack.value.temperature_celsius != null
          ? `${formatDecimal(rack.value.temperature_celsius)} °C`
          : null,
        rack.value.humidity_percent != null
          ? `${formatDecimal(rack.value.humidity_percent)} % humidity`
          : null,
      ]
        .filter(Boolean)
        .join(' · ')
    : ''
  add(
    'Location',
    rack.value
      ? [rack.value.name, w.slot_label, climate].filter(Boolean).join(' · ')
      : 'Not in a rack',
    'mdi-map-marker-outline',
  )
  return rows
})

async function change(kind: 'tickOff' | 'addBottle') {
  if (!wine.value) return
  busy.value = true
  await cellar[kind](wine.value.id)
  busy.value = false
}

async function remove() {
  if (!wine.value) return
  busy.value = true
  const name = wine.value.name
  const ok = await cellar.deleteWine(wine.value.id)
  busy.value = false
  if (ok) {
    notify.info(`Deleted ${name}`)
    router.push('/wines')
  }
}
</script>

<template>
  <v-container class="pa-4" style="max-width: 980px">
    <v-btn variant="text" prepend-icon="mdi-arrow-left" to="/wines" class="mb-2">All wines</v-btn>

    <v-progress-linear v-if="!wine && cellar.loading" indeterminate color="primary" />
    <v-empty-state
      v-else-if="!wine"
      icon="mdi-glass-wine"
      title="Wine not found"
      text="It may have been deleted or is no longer shared with you."
    />

    <v-row v-else>
      <v-col cols="12" md="4">
        <WinePicture
          :photo-url="showBack && wine.photo_back_url ? wine.photo_back_url : wine.photo_url"
          :wine-type="wine.wine_type"
          :height="280"
          :icon-size="96"
        />
        <v-btn-toggle
          v-if="wine.photo_back_url"
          v-model="showBack"
          mandatory
          density="compact"
          variant="outlined"
          divided
          class="mt-2"
        >
          <v-btn :value="false" size="small">Front</v-btn>
          <v-btn :value="true" size="small">Back label</v-btn>
        </v-btn-toggle>
      </v-col>
      <v-col cols="12" md="8">
        <div class="d-flex align-start ga-2">
          <div class="flex-grow-1">
            <v-chip color="primary" variant="flat" size="small" label class="mb-2">{{
              wine.vintage
            }}</v-chip>
            <h1 class="text-h4">{{ wine.name }}</h1>
            <SharedBadge :entry="wine" show-writable />
          </div>
          <template v-if="!readOnly">
            <v-btn
              icon="mdi-pencil"
              variant="text"
              aria-label="Edit wine"
              @click="editOpen = true"
            />
            <v-btn
              icon="mdi-delete-outline"
              variant="text"
              color="error"
              aria-label="Delete wine"
              @click="deleteOpen = true"
            />
          </template>
        </div>

        <div class="d-flex flex-wrap ga-1 my-2">
          <v-chip v-for="g in splitGrapes(wine.varietal)" :key="g" size="small" variant="tonal">{{
            g
          }}</v-chip>
        </div>
        <v-rating
          v-if="wine.tasting_rating"
          :model-value="wine.tasting_rating"
          readonly
          color="secondary"
          density="compact"
        />

        <v-card variant="tonal" class="my-4">
          <v-card-text class="d-flex align-center ga-2">
            <v-btn
              icon="mdi-minus"
              variant="text"
              aria-label="Tick off a bottle"
              :disabled="readOnly || wine.quantity <= 0"
              :loading="busy"
              @click="change('tickOff')"
            />
            <div
              class="text-h6 flex-grow-1 text-center"
              :class="{ 'text-error': wine.quantity <= 0 }"
            >
              {{ wine.quantity }} {{ wine.quantity === 1 ? 'bottle' : 'bottles' }} in stock
            </div>
            <v-btn
              icon="mdi-plus"
              variant="text"
              aria-label="Add a bottle"
              :disabled="readOnly"
              :loading="busy"
              @click="change('addBottle')"
            />
          </v-card-text>
        </v-card>

        <v-list density="compact" class="bg-transparent">
          <v-list-item
            v-for="row in details"
            :key="row.label"
            :prepend-icon="row.icon"
            :title="row.value"
            :subtitle="row.label"
          />
        </v-list>

        <v-card v-if="wine.comments" variant="outlined" class="mt-2" title="Tasting notes">
          <v-card-text class="text-pre-wrap">{{ wine.comments }}</v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <WineFormDialog v-model="editOpen" :wine="wine" />
    <ConfirmDialog
      v-model="deleteOpen"
      title="Delete wine?"
      :text="`'${wine?.name} (${wine?.vintage})' and its picture will be removed from the collection.`"
      :busy="busy"
      @confirm="remove"
    />
  </v-container>
</template>
