<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { apiKeysApi } from '@/api'
import type { ApiKey } from '@/api/types'
import { useNotifyStore } from '@/stores/notify'
import { formatDate, formatDateTime } from '@/utils/format'
import ConfirmDialog from './ConfirmDialog.vue'

/** The own API keys: list, create (the key is shown once) and delete. */
const notify = useNotifyStore()

const keys = ref<ApiKey[]>([])
async function load() {
  try {
    keys.value = await apiKeysApi.list()
  } catch (err) {
    notify.error(err, 'Loading the API keys failed')
  }
}
onMounted(load)

const expired = (k: ApiKey) => !!k.expires_at && new Date(k.expires_at) <= new Date()
function describe(k: ApiKey): string {
  return [
    `lck_${k.key_id}…`,
    k.can_write ? 'read and write' : 'read-only',
    k.expires_at
      ? `${expired(k) ? 'expired' : 'expires'} ${formatDate(k.expires_at.slice(0, 10))}`
      : 'does not expire',
    k.last_used_at ? `last used ${formatDateTime(k.last_used_at)}` : 'never used',
  ].join(' · ')
}

// --- Create ---
const LIFETIMES = [
  { title: '30 days', value: 30 },
  { title: '90 days', value: 90 },
  { title: '1 year', value: 365 },
  { title: 'No expiry', value: 0 },
]
const createOpen = ref(false)
const busy = ref(false)
const form = ref({ name: '', can_write: false, days: 365 })
/** The new key while its dialog is open; it cannot be shown again afterwards */
const created = ref<string | null>(null)

function openCreate() {
  form.value = { name: '', can_write: false, days: 365 }
  created.value = null
  createOpen.value = true
}

async function create() {
  if (!form.value.name.trim()) return
  busy.value = true
  try {
    const { name, can_write, days } = form.value
    const expires_at = days ? new Date(Date.now() + days * 86_400_000).toISOString() : null
    created.value = (await apiKeysApi.create({ name: name.trim(), can_write, expires_at })).key
    await load()
  } catch (err) {
    notify.error(err, 'Creating the API key failed')
  } finally {
    busy.value = false
  }
}

async function copy() {
  try {
    await navigator.clipboard.writeText(created.value ?? '')
    notify.info('Copied')
  } catch {
    notify.error('Copying is not possible here, please select the key and copy it yourself')
  }
}

// --- Delete ---
const deleting = ref<ApiKey | null>(null)
async function remove() {
  if (!deleting.value) return
  busy.value = true
  try {
    await apiKeysApi.remove(deleting.value.key_id)
    deleting.value = null
    await load()
  } catch (err) {
    notify.error(err, 'Deleting the API key failed')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <v-card title="API keys" prepend-icon="mdi-key-outline">
    <v-card-text>
      For scripts and other programs that use your cellar. A key reaches your wines, racks,
      merchants and pictures, never your account settings.
      <v-list v-if="keys.length" class="mt-2" lines="two">
        <v-list-item v-for="k in keys" :key="k.key_id" class="px-0">
          <v-list-item-title>{{ k.name }}</v-list-item-title>
          <v-list-item-subtitle :class="{ 'text-error': expired(k) }" class="key-details">{{
            describe(k)
          }}</v-list-item-subtitle>
          <template #append>
            <v-btn
              icon="mdi-delete-outline"
              variant="text"
              size="small"
              color="error"
              :aria-label="`Delete API key ${k.name}`"
              @click="deleting = k"
            />
          </template>
        </v-list-item>
      </v-list>
      <div class="d-flex mt-2">
        <v-spacer /><v-btn variant="tonal" prepend-icon="mdi-plus" @click="openCreate"
          >New API key</v-btn
        >
      </div>
    </v-card-text>

    <v-dialog v-model="createOpen" max-width="520" :persistent="!!created">
      <v-card :title="created ? 'Your new API key' : 'New API key'">
        <v-card-text v-if="created">
          <p class="mb-3">Copy it now, it cannot be shown again.</p>
          <v-text-field
            :model-value="created"
            readonly
            aria-label="API key"
            append-inner-icon="mdi-content-copy"
            class="key"
            hide-details
            @click:append-inner="copy"
            @focus="($event.target as HTMLInputElement).select()"
          />
          <p class="mt-3 text-body-2 text-medium-emphasis">
            Send it as a header: <code>Authorization: Bearer lck_…</code>
          </p>
        </v-card-text>
        <v-card-text v-else class="pt-2">
          <v-form @submit.prevent="create">
            <v-text-field
              v-model="form.name"
              label="Name *"
              placeholder="e.g. Home Assistant"
              maxlength="100"
              autocomplete="off"
              autofocus
            />
            <v-select v-model="form.days" :items="LIFETIMES" label="Valid for" />
            <v-switch
              v-model="form.can_write"
              color="primary"
              label="May also change data"
              hide-details
            />
          </v-form>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <template v-if="created">
            <v-btn @click="createOpen = false">Close</v-btn>
            <v-btn color="primary" variant="flat" prepend-icon="mdi-content-copy" @click="copy"
              >Copy</v-btn
            >
          </template>
          <template v-else>
            <v-btn @click="createOpen = false">Cancel</v-btn>
            <v-btn
              color="primary"
              variant="flat"
              :loading="busy"
              :disabled="!form.name.trim()"
              @click="create"
              >Create</v-btn
            >
          </template>
        </v-card-actions>
      </v-card>
    </v-dialog>
    <ConfirmDialog
      :model-value="!!deleting"
      title="Delete API key?"
      :text="`Programs using “${deleting?.name}” lose access at once.`"
      :busy="busy"
      @update:model-value="(v) => !v && (deleting = null)"
      @confirm="remove"
    />
  </v-card>
</template>

<style scoped>
.key :deep(input) {
  font-family: monospace;
}
/* On phones the details need more than Vuetify's two lines */
.key-details {
  -webkit-line-clamp: 4;
  line-clamp: 4;
}
</style>
