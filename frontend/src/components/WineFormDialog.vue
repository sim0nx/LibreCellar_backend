<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { imagesApi } from '@/api'
import type { CellarLocation, PriceTier, Wine, WineType } from '@/api/types'
import { PRICE_TIERS, WINE_TYPES } from '@/api/types'
import { splitGrapes, useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'
import {
  formatDecimalInput,
  localCurrency,
  parseDecimal,
  selectableCurrencies,
} from '@/utils/format'
import { PRICE_TIER_INFO, WINE_TYPE_LABELS } from '@/utils/labels'
import CountryField from './CountryField.vue'
import WinePicture from './WinePicture.vue'

/** Add a wine (no `wine`) or edit one. Saving goes to the server; the dialog closes on success. */
const props = defineProps<{ wine?: Wine | null }>()
const open = defineModel<boolean>({ required: true })

const cellar = useCellarStore()
const notify = useNotifyStore()

const isNew = computed(() => !props.wine)
const currencies = selectableCurrencies()
// Placeholder in the browser's number format, e.g. "13,5" or "13.5"
const example = (n: number) => formatDecimalInput(n)

interface FormState {
  name: string
  vintage: number | null
  wine_type: WineType
  producer: string
  country: string | null
  region: string
  grapes: string[]
  size: string
  alcohol: string
  quantity: number
  price: string
  currency: string
  price_tier: PriceTier
  purchase_date: string
  purchase_location: string | null
  barcode: string
  tasting_rating: number
  comments: string
  photo_url: string | null
  photo_back_url: string | null
  location_id: string | null
  slot_row: number | null
  slot_column: number | null
}

const form = ref<FormState>(blank())
const formRef = ref<{ validate: () => Promise<{ valid: boolean }> } | null>(null)
const saving = ref(false)
const uploading = ref(false)

function blank(): FormState {
  return {
    name: '',
    vintage: new Date().getFullYear(),
    wine_type: 'RED',
    producer: '',
    country: null,
    region: '',
    grapes: [],
    size: '0.75L',
    alcohol: '',
    quantity: 1,
    price: '',
    currency: localCurrency(),
    price_tier: 'NORMAL',
    purchase_date: '',
    purchase_location: null,
    barcode: '',
    tasting_rating: 0,
    comments: '',
    photo_url: null,
    photo_back_url: null,
    location_id: null,
    slot_row: null,
    slot_column: null,
  }
}

function fromWine(w: Wine): FormState {
  return {
    name: w.name,
    vintage: w.vintage,
    wine_type: w.wine_type,
    producer: w.producer ?? '',
    country: w.country ?? null,
    region: w.region ?? '',
    grapes: splitGrapes(w.varietal),
    size: w.size || '0.75L',
    alcohol: formatDecimalInput(w.alcohol_percent),
    quantity: w.quantity,
    price: formatDecimalInput(w.purchase_price),
    // Wines saved before currencies existed get the local currency once edited
    currency: w.currency || localCurrency(),
    price_tier: w.price_tier || 'NORMAL',
    purchase_date: w.purchase_date ?? '',
    purchase_location: w.purchase_location ?? null,
    barcode: w.barcode ?? '',
    tasting_rating: w.tasting_rating ?? 0,
    comments: w.comments ?? '',
    photo_url: w.photo_url ?? null,
    photo_back_url: w.photo_back_url ?? null,
    location_id: w.location_id ?? null,
    slot_row: w.slot_row ?? null,
    slot_column: w.slot_column ?? null,
  }
}

watch(open, (isOpen) => {
  if (isOpen) form.value = props.wine ? fromWine(props.wine) : blank()
})

/** Racks the wine may go into: editable ones of the wine's collection (any editable one when new). */
const racks = computed(() =>
  cellar.racks.filter(
    (r) => r.access !== 'read' && (!props.wine?.owner || !r.owner || r.owner === props.wine.owner),
  ),
)
const selectedRack = computed<CellarLocation | undefined>(() =>
  form.value.location_id ? cellar.racksById.get(form.value.location_id) : undefined,
)
/** Bottles of other wines per slot of the selected rack; a slot can hold several wines. */
const bottlesInSlot = computed(() => {
  const counts = new Map<string, number>()
  for (const w of cellar.wines) {
    if (w.id !== props.wine?.id && w.location_id === form.value.location_id && w.slot_row != null) {
      const key = `${w.slot_row}:${w.slot_column}`
      counts.set(key, (counts.get(key) ?? 0) + w.quantity)
    }
  }
  return counts
})
const rowItems = computed(() =>
  Array.from({ length: selectedRack.value?.rows ?? 0 }, (_, i) => ({
    title: `Row ${i + 1}`,
    value: i,
  })),
)
const columnItems = computed(() =>
  Array.from({ length: selectedRack.value?.columns ?? 0 }, (_, i) => {
    const taken =
      form.value.slot_row != null ? bottlesInSlot.value.get(`${form.value.slot_row}:${i}`) : 0
    return {
      title: `Slot ${i + 1}`,
      value: i,
      props: { subtitle: taken ? `${taken} bottle${taken === 1 ? '' : 's'} already there` : '' },
    }
  }),
)
/** A slot belongs to its rack: picking another rack (not loading the form) clears it. */
function onRackChanged(id: string | null) {
  form.value.location_id = id
  form.value.slot_row = null
  form.value.slot_column = null
}

const tierItems = PRICE_TIERS.map((t) => ({ title: PRICE_TIER_INFO[t].label, value: t }))
const typeItems = WINE_TYPES.map((t) => ({ title: WINE_TYPE_LABELS[t], value: t }))
const merchantNames = computed(() => cellar.merchants.map((m) => m.name))

/** The grape list, the wine type's colour first, then grapes only found on wines. */
const grapeItems = computed(() => {
  const color = { RED: 'RED', ROSE: 'RED', WHITE: 'WHITE' }[form.value.wine_type as string]
  const listed = [...cellar.grapes].sort(
    (a, b) => Number(b.color === color) - Number(a.color === color) || a.name.localeCompare(b.name),
  )
  const names = listed.map((g) => g.name)
  const seen = new Set(names.map((n) => n.toLowerCase()))
  return [...names, ...cellar.knownGrapes.filter((g) => !seen.has(g.toLowerCase()))]
})

const rules = {
  required: (v: unknown) =>
    (v !== null && v !== undefined && String(v).trim() !== '') || 'Required',
  decimal: (v: string) =>
    !v.trim() || parseDecimal(v) !== null || `Enter a number, e.g. ${example(12.5)}`,
  vintage: (v: number | null) => (v !== null && v >= 1800 && v <= 2200) || 'Enter a year',
}

/** The two pictures of a wine: the front label and, optionally, the back label */
const pictures = [
  { field: 'photo_url', label: 'Front picture', icon: 'mdi-camera' },
  { field: 'photo_back_url', label: 'Back label (optional)', icon: 'mdi-camera-flip-outline' },
] as const

async function onPhotoSelected(field: 'photo_url' | 'photo_back_url', files: File | File[] | null) {
  const file = Array.isArray(files) ? files[0] : files
  if (!file) return
  uploading.value = true
  try {
    form.value[field] = (await imagesApi.upload(file)).filename
  } catch (err) {
    notify.error(err, 'Uploading the picture failed')
  } finally {
    uploading.value = false
  }
}

async function save() {
  if (!(await formRef.value?.validate())?.valid) return
  const f = form.value
  const slotted = f.location_id && f.slot_row != null && f.slot_column != null
  const wine: Wine = {
    ...props.wine,
    id: props.wine?.id ?? crypto.randomUUID(),
    name: f.name.trim(),
    vintage: f.vintage ?? new Date().getFullYear(),
    wine_type: f.wine_type,
    producer: f.producer.trim() || null,
    country: f.country?.trim() || null,
    region: f.region.trim() || null,
    varietal:
      f.grapes
        .map((g) => g.trim())
        .filter(Boolean)
        .join(', ') || null,
    size: f.size.trim() || '0.75L',
    alcohol_percent: parseDecimal(f.alcohol),
    quantity: Math.max(0, Math.round(f.quantity)),
    purchase_price: parseDecimal(f.price),
    currency: f.currency,
    price_tier: f.price_tier,
    purchase_date: f.purchase_date || null,
    purchase_location: f.purchase_location?.trim() || null,
    barcode: f.barcode.trim() || null,
    tasting_rating: f.tasting_rating || null,
    comments: f.comments.trim() || null,
    photo_url: f.photo_url,
    photo_back_url: f.photo_back_url,
    location_id: f.location_id,
    slot_row: slotted ? f.slot_row : null,
    slot_column: slotted ? f.slot_column : null,
    slot_label: slotted ? `Row ${f.slot_row! + 1}, Slot ${f.slot_column! + 1}` : null,
  }
  saving.value = true
  const ok = await cellar.saveWine(wine, isNew.value)
  saving.value = false
  if (ok) {
    notify.info(isNew.value ? `Added ${wine.name}` : `Saved ${wine.name}`)
    open.value = false
  }
}
</script>

<template>
  <v-dialog v-model="open" max-width="860" scrollable>
    <v-card :title="isNew ? 'Add wine' : `Edit ${wine?.name}`">
      <v-card-text>
        <v-form ref="formRef" @submit.prevent="save">
          <v-row dense>
            <v-col cols="12" sm="8">
              <v-text-field
                v-model="form.name"
                label="Name *"
                :rules="[rules.required]"
                autofocus
              />
            </v-col>
            <v-col cols="6" sm="4">
              <v-number-input
                v-model="form.vintage"
                label="Vintage *"
                :rules="[rules.vintage]"
                control-variant="hidden"
              />
            </v-col>
            <v-col cols="6" sm="4">
              <v-select v-model="form.wine_type" :items="typeItems" label="Type" />
            </v-col>
            <v-col cols="12" sm="8">
              <v-text-field v-model="form.producer" label="Producer" />
            </v-col>
            <v-col cols="12" sm="6">
              <CountryField v-model="form.country" />
            </v-col>
            <v-col cols="12" sm="6">
              <v-text-field v-model="form.region" label="Region" />
            </v-col>
            <v-col cols="12">
              <v-combobox
                v-model="form.grapes"
                :items="grapeItems"
                label="Grape varieties"
                multiple
                chips
                closable-chips
                hint="Type a grape and press Enter"
              />
            </v-col>
            <v-col cols="4">
              <v-text-field v-model="form.size" label="Bottle size" />
            </v-col>
            <v-col cols="4">
              <v-text-field
                v-model="form.alcohol"
                label="Alcohol %"
                inputmode="decimal"
                :placeholder="example(13.5)"
                :rules="[rules.decimal]"
              />
            </v-col>
            <v-col cols="4">
              <v-number-input
                v-model="form.quantity"
                label="Bottles"
                :min="0"
                control-variant="split"
              />
            </v-col>

            <v-col cols="12" sm="4">
              <v-text-field
                v-model="form.price"
                :label="`Purchase price (${form.currency})`"
                inputmode="decimal"
                :placeholder="example(45)"
                :rules="[rules.decimal]"
              />
            </v-col>
            <v-col cols="12" sm="4">
              <v-autocomplete
                v-model="form.currency"
                :items="currencies"
                item-title="title"
                item-value="code"
                label="Currency"
              />
            </v-col>
            <v-col cols="12" sm="4">
              <v-select v-model="form.price_tier" :items="tierItems" label="Price tier" />
            </v-col>
            <v-col cols="12" sm="6">
              <v-text-field v-model="form.purchase_date" label="Purchase date" type="date" />
            </v-col>
            <v-col cols="12" sm="6">
              <v-combobox
                v-model="form.purchase_location"
                :items="merchantNames"
                label="Bought at"
              />
            </v-col>

            <v-col cols="12" sm="6">
              <v-select
                :model-value="form.location_id"
                :items="racks"
                item-title="name"
                item-value="id"
                label="Rack"
                clearable
                :hint="isNew ? 'A wine placed in a rack joins the rack\'s collection' : undefined"
                persistent-hint
                @update:model-value="onRackChanged"
              />
            </v-col>
            <v-col cols="6" sm="3">
              <v-select
                v-model="form.slot_row"
                :items="rowItems"
                label="Row"
                :disabled="!selectedRack"
                clearable
              />
            </v-col>
            <v-col cols="6" sm="3">
              <v-select
                v-model="form.slot_column"
                :items="columnItems"
                label="Slot"
                :disabled="!selectedRack || form.slot_row == null"
                clearable
              />
            </v-col>

            <v-col cols="12" sm="6">
              <v-text-field
                v-model="form.barcode"
                label="Barcode"
                prepend-inner-icon="mdi-barcode"
              />
            </v-col>
            <v-col cols="12" sm="6" class="d-flex align-center">
              <span class="text-medium-emphasis mr-3">Rating</span>
              <v-rating
                v-model="form.tasting_rating"
                color="secondary"
                hover
                clearable
                density="comfortable"
              />
            </v-col>
            <v-col cols="12">
              <v-textarea v-model="form.comments" label="Tasting notes" rows="2" auto-grow />
            </v-col>
            <v-col v-for="p in pictures" :key="p.field" cols="12" sm="6">
              <WinePicture
                :photo-url="form[p.field]"
                :wine-type="form.wine_type"
                :height="110"
                class="mb-2"
              />
              <v-file-input
                :label="p.label"
                accept="image/*"
                capture="environment"
                :prepend-icon="p.icon"
                :loading="uploading"
                density="compact"
                @update:model-value="(files) => onPhotoSelected(p.field, files)"
              />
              <v-btn v-if="form[p.field]" variant="text" size="small" @click="form[p.field] = null">
                Remove picture
              </v-btn>
            </v-col>
          </v-row>
        </v-form>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn :disabled="saving" @click="open = false">Cancel</v-btn>
        <v-btn color="primary" variant="flat" :loading="saving" :disabled="uploading" @click="save"
          >Save</v-btn
        >
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
