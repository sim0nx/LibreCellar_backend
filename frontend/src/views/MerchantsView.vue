<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import type { Supplier } from '@/api/types'
import { usePhone } from '@/composables/layout'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import CountryField from '@/components/CountryField.vue'
import SharedBadge from '@/components/SharedBadge.vue'
import { useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'

const { phone } = usePhone()
const cellar = useCellarStore()
const notify = useNotifyStore()

onMounted(() => cellar.ensureLoaded())

const search = ref('')
const formOpen = ref(false)
const editing = ref<Supplier | null>(null)
const toDelete = ref<Supplier | null>(null)
const busy = ref(false)
const formRef = ref<{ validate: () => Promise<{ valid: boolean }> } | null>(null)

// Same choices as the Android app
const MERCHANT_TYPES = [
  'Wine Merchant',
  'Winery Direct',
  'Online Distributor',
  'Auction House',
  'Boutique Caviste',
  'Supermarket / Retail',
]
const DEFAULT_TYPE = MERCHANT_TYPES[0]!

/** Today as yyyy-MM-dd in local time */
const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

const empty = () => ({
  name: '',
  contact_name: '',
  email: '',
  phone: '',
  website: '',
  city: '',
  country: null as string | null,
  notes: '',
  type: DEFAULT_TYPE,
  date_added: today(),
})
const form = ref(empty())

const bottlesFrom = computed(() => {
  const counts = new Map<string, number>()
  for (const w of cellar.wines) {
    const key = w.purchase_location?.trim().toLowerCase()
    if (key) counts.set(key, (counts.get(key) ?? 0) + w.quantity)
  }
  return counts
})

const headers = [
  { title: 'Name', key: 'name' },
  { title: 'Contact', key: 'contact', sortable: false },
  { title: 'Location', key: 'city' },
  { title: 'Bottles', key: 'bottles', sortable: false, align: 'end' as const },
  { title: 'Added', key: 'date_added', align: 'end' as const },
  { title: '', key: 'actions', sortable: false, align: 'end' as const },
]

function openForm(merchant: Supplier | null) {
  editing.value = merchant
  form.value = merchant
    ? {
        name: merchant.name,
        contact_name: merchant.contact_name ?? '',
        email: merchant.email ?? '',
        phone: merchant.phone ?? '',
        website: merchant.website ?? '',
        city: merchant.city ?? '',
        country: merchant.country ?? null,
        notes: merchant.notes ?? '',
        type: merchant.type,
        date_added: merchant.date_added ?? '',
      }
    : empty()
  formOpen.value = true
}

async function save() {
  if (!(await formRef.value?.validate())?.valid) return
  const f = form.value
  const blankToNull = (v: string) => v.trim() || null
  const merchant: Supplier = {
    ...editing.value,
    id: editing.value?.id ?? crypto.randomUUID(),
    name: f.name.trim(),
    contact_name: blankToNull(f.contact_name),
    email: blankToNull(f.email),
    phone: blankToNull(f.phone),
    website: blankToNull(f.website),
    city: blankToNull(f.city),
    country: f.country?.trim() || null,
    notes: blankToNull(f.notes),
    type: f.type,
    date_added: blankToNull(f.date_added),
  }
  busy.value = true
  const ok = await cellar.saveMerchant(merchant, !editing.value)
  busy.value = false
  if (ok) {
    notify.info(`Saved ${merchant.name}`)
    formOpen.value = false
  }
}

async function remove() {
  if (!toDelete.value) return
  busy.value = true
  const name = toDelete.value.name
  const ok = await cellar.deleteMerchant(toDelete.value.id)
  busy.value = false
  toDelete.value = null
  if (ok) notify.info(`Deleted ${name}`)
}
</script>

<template>
  <v-container fluid class="pa-4">
    <div class="d-flex flex-wrap align-center ga-3 mb-3">
      <div>
        <div class="text-h5">Merchants</div>
        <div class="text-body-2 text-medium-emphasis">Wine shops, wineries and suppliers</div>
      </div>
      <v-spacer />
      <v-btn color="primary" prepend-icon="mdi-plus" @click="openForm(null)">Add merchant</v-btn>
    </div>

    <v-text-field
      v-model="search"
      prepend-inner-icon="mdi-magnify"
      label="Search merchants"
      clearable
      hide-details
      class="mb-3"
    />

    <v-data-table
      :headers="headers"
      :items="cellar.merchants"
      :search="search"
      :loading="cellar.loading && !cellar.loaded"
      item-value="id"
      density="comfortable"
      no-data-text="No merchants yet"
    >
      <template #[`item.name`]="{ item }">
        <div class="font-weight-medium">
          {{ item.name }} <SharedBadge :entry="item" icon-only />
        </div>
        <div class="text-caption text-medium-emphasis">{{ item.type }}</div>
        <a
          v-if="item.website"
          :href="item.website"
          target="_blank"
          rel="noopener"
          class="text-caption"
          >{{ item.website }}</a
        >
      </template>
      <template #[`item.contact`]="{ item }">
        <div>{{ item.contact_name }}</div>
        <div class="text-caption text-medium-emphasis">
          {{ [item.email, item.phone].filter(Boolean).join(' · ') }}
        </div>
      </template>
      <template #[`item.city`]="{ item }">{{
        [item.city, item.country].filter(Boolean).join(', ')
      }}</template>
      <template #[`item.bottles`]="{ item }">{{
        bottlesFrom.get(item.name.trim().toLowerCase()) ?? 0
      }}</template>
      <template #[`item.date_added`]="{ item }"
        ><span class="text-no-wrap">{{ item.date_added ?? '' }}</span></template
      >
      <template #[`item.actions`]="{ item }">
        <template v-if="item.access !== 'read'">
          <v-btn
            icon="mdi-pencil"
            size="small"
            variant="text"
            aria-label="Edit merchant"
            @click="openForm(item)"
          />
          <v-btn
            icon="mdi-delete-outline"
            size="small"
            variant="text"
            color="error"
            aria-label="Delete merchant"
            @click="toDelete = item"
          />
        </template>
      </template>
    </v-data-table>

    <v-dialog :fullscreen="phone" v-model="formOpen" max-width="620" scrollable>
      <v-card :title="editing ? `Edit ${editing.name}` : 'Add merchant'">
        <v-card-text>
          <v-form ref="formRef" @submit.prevent="save">
            <v-text-field
              v-model="form.name"
              label="Name *"
              :rules="[(v: string) => !!v.trim() || 'Required']"
              autofocus
            />
            <v-row dense>
              <v-col cols="12" sm="6"
                ><v-select v-model="form.type" :items="MERCHANT_TYPES" label="Type"
              /></v-col>
              <v-col cols="12" sm="6"
                ><v-text-field v-model="form.date_added" label="Date added" type="date"
              /></v-col>
              <v-col cols="12" sm="6"
                ><v-text-field v-model="form.contact_name" label="Contact person"
              /></v-col>
              <v-col cols="12" sm="6"
                ><v-text-field v-model="form.phone" label="Phone" type="tel"
              /></v-col>
              <v-col cols="12" sm="6"
                ><v-text-field v-model="form.email" label="E-mail" type="email"
              /></v-col>
              <v-col cols="12" sm="6"
                ><v-text-field v-model="form.website" label="Website" type="url"
              /></v-col>
              <v-col cols="12" sm="6"><v-text-field v-model="form.city" label="City" /></v-col>
              <v-col cols="12" sm="6"><CountryField v-model="form.country" /></v-col>
            </v-row>
            <v-textarea v-model="form.notes" label="Notes" rows="2" auto-grow />
          </v-form>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn :disabled="busy" @click="formOpen = false">Cancel</v-btn>
          <v-btn color="primary" variant="flat" :loading="busy" @click="save">Save</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <ConfirmDialog
      :model-value="!!toDelete"
      title="Delete merchant?"
      :text="`'${toDelete?.name}' will be deleted. Wines bought there are kept.`"
      :busy="busy"
      @update:model-value="(v) => !v && (toDelete = null)"
      @confirm="remove"
    />
  </v-container>
</template>
