<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import type { CellarLocation, PriceTier, Wine, WineType } from '@/api/types'
import { PRICE_TIERS, WINE_TYPES } from '@/api/types'
import { usePhone } from '@/composables/layout'
import { splitGrapes, useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'
import {
  formatDecimalInput,
  localCurrency,
  parseDecimal,
  selectableCurrencies,
} from '@/utils/format'
import { PRICE_TIER_INFO, WINE_TYPE_LABELS } from '@/utils/labels'
import BarcodeScanner from './BarcodeScanner.vue'
import CountryField from './CountryField.vue'
import PhotoField from './PhotoField.vue'

/**
 * Add a wine (no `wine`, optionally with a `barcode` just scanned) or edit one. Saving goes to the
 * server; the dialog closes on success. On phones a new wine is entered in steps.
 */
const props = defineProps<{ wine?: Wine | null; barcode?: string }>()
const open = defineModel<boolean>({ required: true })

const cellar = useCellarStore()
const notify = useNotifyStore()
const { phone } = usePhone()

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
const uploadingFront = ref(false)
const uploadingBack = ref(false)
const uploading = computed(() => uploadingFront.value || uploadingBack.value)
const scannerOpen = ref(false)

// --- Steps (new wines on phones); all fields stay in one form, a step only shows its part ---
const STEPS = ['Barcode', 'Label photos', 'Wine details', 'Place in the cellar'] as const
const step = ref(1)
/** Decided when the dialog opens, so turning the phone does not rearrange a half-filled form */
const inSteps = ref(false)
const shown = (n: number) => !inSteps.value || step.value === n
const lastStep = computed(() => step.value === STEPS.length)
const title = computed(() => {
  if (!isNew.value) return `Edit ${props.wine?.name}`
  return inSteps.value ? STEPS[step.value - 1] : 'Add wine'
})

async function nextStep() {
  // Only the details have fields to check
  if (step.value === 3 && !(await formRef.value?.validate())?.valid) return
  step.value++
}

/** Enter goes on to the next step, and saves in the last one. */
function onSubmit() {
  if (inSteps.value && !lastStep.value) nextStep()
  else save()
}

function onScanned(code: string) {
  form.value.barcode = code
  scannerOpen.value = false
}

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
  if (!isOpen) return
  form.value = props.wine ? fromWine(props.wine) : { ...blank(), barcode: props.barcode ?? '' }
  inSteps.value = phone.value && !props.wine
  // A barcode that was just scanned needs no step of its own
  step.value = props.barcode ? 2 : 1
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

async function save() {
  if (!(await formRef.value?.validate())?.valid) {
    // The fields that need attention are among the details
    step.value = 3
    return
  }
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
  <v-dialog v-model="open" max-width="860" scrollable :fullscreen="phone" :persistent="inSteps">
    <v-card :title="title" :subtitle="inSteps ? `Step ${step} of ${STEPS.length}` : undefined">
      <v-progress-linear
        v-if="inSteps"
        :model-value="(step / STEPS.length) * 100"
        color="primary"
        class="flex-grow-0"
      />
      <!-- Room for the labels on the border of the first fields -->
      <v-card-text class="pt-2">
        <v-form ref="formRef" @submit.prevent="onSubmit">
          <v-row dense>
            <div v-show="shown(3)" class="fields">
              <v-col cols="12" sm="8">
                <v-text-field
                  v-model="form.name"
                  label="Name *"
                  :rules="[rules.required]"
                  :autofocus="!inSteps"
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
              <v-col cols="6" sm="4">
                <v-text-field v-model="form.size" label="Bottle size" />
              </v-col>
              <v-col cols="6" sm="4">
                <v-text-field
                  v-model="form.alcohol"
                  label="Alcohol %"
                  inputmode="decimal"
                  :placeholder="example(13.5)"
                  :rules="[rules.decimal]"
                />
              </v-col>
              <v-col cols="12" sm="4">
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
            </div>

            <div v-show="shown(4)" class="fields">
              <v-col v-if="inSteps && !racks.length" cols="12" class="text-medium-emphasis">
                You have no racks yet. Save the wine now and place it later.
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
            </div>

            <div v-show="shown(1)" class="fields">
              <v-col v-if="inSteps" cols="12" class="text-center">
                <v-btn
                  size="x-large"
                  color="primary"
                  prepend-icon="mdi-barcode-scan"
                  class="my-6"
                  @click="scannerOpen = true"
                  >Scan barcode</v-btn
                >
              </v-col>
              <v-col cols="12" sm="6">
                <v-text-field
                  v-model="form.barcode"
                  :label="inSteps ? 'Or type it (optional)' : 'Barcode'"
                  prepend-inner-icon="mdi-barcode"
                  autocomplete="off"
                >
                  <template v-if="!inSteps" #append-inner>
                    <v-btn
                      icon="mdi-barcode-scan"
                      variant="text"
                      size="small"
                      aria-label="Scan barcode"
                      @click="scannerOpen = true"
                    />
                  </template>
                </v-text-field>
              </v-col>
            </div>

            <div v-show="shown(3)" class="fields">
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
            </div>

            <div v-show="shown(2)" class="fields">
              <v-col cols="12" sm="6">
                <PhotoField
                  v-model="form.photo_url"
                  v-model:uploading="uploadingFront"
                  label="Front picture"
                  :wine-type="form.wine_type"
                />
              </v-col>
              <v-col cols="12" sm="6">
                <PhotoField
                  v-model="form.photo_back_url"
                  v-model:uploading="uploadingBack"
                  label="Back label (optional)"
                  :wine-type="form.wine_type"
                />
              </v-col>
            </div>
          </v-row>
        </v-form>
      </v-card-text>
      <v-card-actions>
        <v-btn :disabled="saving" @click="open = false">Cancel</v-btn>
        <v-spacer />
        <v-btn v-if="inSteps && step > 1" :disabled="saving" @click="step--">Back</v-btn>
        <v-btn v-if="inSteps && !lastStep" color="primary" variant="flat" @click="nextStep">
          {{ step === 1 && !form.barcode.trim() ? 'Skip' : 'Next' }}
        </v-btn>
        <v-btn
          v-else
          color="primary"
          variant="flat"
          :loading="saving"
          :disabled="uploading"
          @click="save"
          >Save</v-btn
        >
      </v-card-actions>
    </v-card>

    <v-dialog v-model="scannerOpen" max-width="560" :fullscreen="phone">
      <v-card title="Scan barcode">
        <v-card-text>
          <BarcodeScanner v-if="scannerOpen" @scanned="onScanned" />
        </v-card-text>
        <v-card-actions
          ><v-spacer /><v-btn @click="scannerOpen = false">Cancel</v-btn></v-card-actions
        >
      </v-card>
    </v-dialog>
  </v-dialog>
</template>

<style scoped>
/* Groups the fields of a step without a box of its own: the columns stay in the form's grid */
.fields {
  display: contents;
}
/* Full screen on an iPhone: keep the buttons clear of the home indicator */
.v-card-actions {
  padding-bottom: calc(8px + env(safe-area-inset-bottom, 0px));
}
</style>
