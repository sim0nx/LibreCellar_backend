<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import type { CellarLocation } from '@/api/types'
import { usePhone } from '@/composables/layout'
import { useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'
import { formatDecimalInput, parseDecimal } from '@/utils/format'

const { phone } = usePhone()
const props = defineProps<{ rack?: CellarLocation | null }>()
const open = defineModel<boolean>({ required: true })
const emit = defineEmits<{ saved: [id: string] }>()

const cellar = useCellarStore()
const notify = useNotifyStore()

const COLORS = [
  '#6B1D2F',
  '#88253B',
  '#5D4037',
  '#3E2723',
  '#B8962E',
  '#4A7C59',
  '#37474F',
  '#1E3A5F',
]

const isNew = computed(() => !props.rack)
const form = ref({
  name: '',
  rows: 4,
  columns: 6,
  description: '',
  temperature: '',
  humidity: '',
  color: COLORS[0]!,
})
const formRef = ref<{ validate: () => Promise<{ valid: boolean }> } | null>(null)
const saving = ref(false)

watch(open, (isOpen) => {
  if (!isOpen) return
  const r = props.rack
  form.value = r
    ? {
        name: r.name,
        rows: r.rows,
        columns: r.columns,
        description: r.description ?? '',
        temperature: formatDecimalInput(r.temperature_celsius),
        humidity: formatDecimalInput(r.humidity_percent),
        color: r.color_hex,
      }
    : {
        name: '',
        rows: 4,
        columns: 6,
        description: '',
        temperature: '',
        humidity: '',
        color: COLORS[0]!,
      }
})

const shrinking = computed(
  () =>
    !!props.rack && (form.value.rows < props.rack.rows || form.value.columns < props.rack.columns),
)

const rules = {
  required: (v: string) => !!v.trim() || 'Required',
  size: (v: number | null) => (v !== null && v >= 1 && v <= 50) || '1 to 50',
  decimal: (v: string) => !v.trim() || parseDecimal(v) !== null || 'Enter a number',
}

async function save() {
  if (!(await formRef.value?.validate())?.valid) return
  const f = form.value
  const rack: CellarLocation = {
    ...props.rack,
    id: props.rack?.id ?? crypto.randomUUID(),
    name: f.name.trim(),
    rows: f.rows,
    columns: f.columns,
    description: f.description.trim() || null,
    temperature_celsius: parseDecimal(f.temperature),
    humidity_percent: parseDecimal(f.humidity),
    color_hex: f.color,
  }
  saving.value = true
  const ok = await cellar.saveRack(rack, isNew.value)
  saving.value = false
  if (ok) {
    notify.info(isNew.value ? `Added rack ${rack.name}` : `Saved rack ${rack.name}`)
    emit('saved', rack.id)
    open.value = false
  }
}
</script>

<template>
  <v-dialog :fullscreen="phone" v-model="open" max-width="560">
    <v-card :title="isNew ? 'Add rack' : `Edit ${rack?.name}`">
      <v-card-text>
        <v-form ref="formRef" @submit.prevent="save">
          <v-text-field v-model="form.name" label="Name *" :rules="[rules.required]" autofocus />
          <v-row dense>
            <v-col cols="6"
              ><v-number-input
                v-model="form.rows"
                label="Rows"
                :min="1"
                :max="50"
                :rules="[rules.size]"
            /></v-col>
            <v-col cols="6"
              ><v-number-input
                v-model="form.columns"
                label="Slots per row"
                :min="1"
                :max="50"
                :rules="[rules.size]"
            /></v-col>
            <v-col cols="6"
              ><v-text-field
                v-model="form.temperature"
                label="Temperature °C"
                inputmode="decimal"
                :rules="[rules.decimal]"
            /></v-col>
            <v-col cols="6"
              ><v-text-field
                v-model="form.humidity"
                label="Humidity %"
                inputmode="decimal"
                :rules="[rules.decimal]"
            /></v-col>
          </v-row>
          <v-alert v-if="shrinking" type="warning" variant="tonal" density="compact" class="mb-3">
            Bottles in slots that no longer exist stay in the rack without a slot.
          </v-alert>
          <v-textarea v-model="form.description" label="Description" rows="2" auto-grow />
          <div class="text-body-2 text-medium-emphasis mb-1">Colour</div>
          <v-chip-group v-model="form.color" mandatory>
            <v-chip
              v-for="c in COLORS"
              :key="c"
              :value="c"
              :color="c"
              variant="flat"
              size="small"
              :aria-label="c"
            >
              <v-icon v-if="form.color === c" icon="mdi-check" />
            </v-chip>
          </v-chip-group>
        </v-form>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn :disabled="saving" @click="open = false">Cancel</v-btn>
        <v-btn color="primary" variant="flat" :loading="saving" @click="save">Save</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
