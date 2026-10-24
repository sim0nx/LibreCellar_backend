<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { profileApi, sharingApi } from '@/api'
import type { Collection, Share, SharePermission } from '@/api/types'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'
import { formatDate } from '@/utils/format'

const auth = useAuthStore()
const cellar = useCellarStore()
const notify = useNotifyStore()

const shares = ref<Share[]>([])
const collections = ref<Collection[]>([])
const loading = ref(false)

const permissionItems = [
  { title: 'Read-only', value: 'read' },
  { title: 'Read & write', value: 'write' },
]

async function load() {
  loading.value = true
  try {
    ;[shares.value, collections.value] = await Promise.all([
      sharingApi.shares(),
      sharingApi.collections(),
    ])
  } catch (err) {
    notify.error(err, 'Loading sharing failed')
  } finally {
    loading.value = false
  }
}
onMounted(load)

// --- Invite with username autocomplete ---
const inviteName = ref<string | null>(null)
const invitePermission = ref<SharePermission>('read')
const suggestions = ref<string[]>([])
const searching = ref(false)
let searchTimer: ReturnType<typeof setTimeout> | undefined

function onSearch(text: string | null) {
  clearTimeout(searchTimer)
  const q = text?.trim() ?? ''
  if (!q) {
    suggestions.value = []
    return
  }
  searchTimer = setTimeout(async () => {
    searching.value = true
    try {
      suggestions.value = await sharingApi.searchUsers(q)
    } catch {
      suggestions.value = [] // suggestions are best effort
    } finally {
      searching.value = false
    }
  }, 200)
}

async function invite() {
  const name = inviteName.value?.trim()
  if (!name) return
  try {
    await sharingApi.share(name, invitePermission.value)
    notify.info(`Shared your collection with ${name}`)
    inviteName.value = null
    suggestions.value = []
    await load()
  } catch (err) {
    notify.error(err, 'Sharing failed')
  }
}

async function changePermission(share: Share, permission: SharePermission) {
  try {
    await sharingApi.share(share.username, permission)
    notify.info(
      `${share.username} now has ${permission === 'write' ? 'read & write' : 'read-only'} access`,
    )
    await load()
  } catch (err) {
    notify.error(err, 'Changing access failed')
  }
}

const revoking = ref<Share | null>(null)
async function revoke() {
  const share = revoking.value
  if (!share) return
  revoking.value = null
  try {
    await sharingApi.revoke(share.username)
    notify.info(`${share.username} no longer has access`)
    await load()
  } catch (err) {
    notify.error(err, 'Revoking access failed')
  }
}

// --- Collections shared with me ---
const incoming = computed(() => collections.value.filter((c) => c.permission !== 'owner'))
const leaving = ref<Collection | null>(null)
async function leave() {
  const c = leaving.value
  if (!c) return
  leaving.value = null
  try {
    await sharingApi.leave(c.owner)
    notify.info(`You left ${c.owner}'s collection`)
    await Promise.all([load(), auth.refresh(), cellar.reload()])
  } catch (err) {
    notify.error(err, 'Leaving failed')
  }
}

// --- Where new entries go ---
const defaultItems = computed(() =>
  collections.value
    .filter((c) => c.permission !== 'read')
    .map((c) => ({
      title: c.permission === 'owner' ? 'My own collection' : `${c.owner}'s collection`,
      value: c.owner,
    })),
)
const defaultCollection = ref<string | null>(auth.user?.default_collection ?? null)
watch(
  () => auth.user?.default_collection,
  (v) => (defaultCollection.value = v ?? null),
)
async function setDefault(owner: string | null) {
  if (!owner || owner === auth.user?.default_collection) return
  try {
    auth.user = await profileApi.setDefaultCollection(owner === auth.user?.username ? null : owner)
    notify.info('Default collection changed')
  } catch (err) {
    notify.error(err, 'Changing the default collection failed')
    defaultCollection.value = auth.user?.default_collection ?? null
  }
}
</script>

<template>
  <v-container class="pa-4" style="max-width: 900px">
    <div class="text-h5 mb-1">Sharing</div>
    <p class="text-body-2 text-medium-emphasis mb-4">
      Shared users see your wines, cellar grid and merchants together with their own. With read
      &amp; write access they can work on them as if they were their own, which suits a household
      sharing one cellar.
    </p>

    <v-card class="mb-4" title="Invite a user" prepend-icon="mdi-account-plus-outline">
      <v-card-text>
        <v-row dense align="center">
          <v-col cols="12" sm="6">
            <v-combobox
              v-model="inviteName"
              :items="suggestions"
              :loading="searching"
              label="Username"
              prepend-inner-icon="mdi-account-search"
              hide-no-data
              hide-details
              @update:search="onSearch"
            />
          </v-col>
          <v-col cols="7" sm="4">
            <v-select
              v-model="invitePermission"
              :items="permissionItems"
              label="Access"
              hide-details
            />
          </v-col>
          <v-col cols="5" sm="2">
            <v-btn color="primary" block :disabled="!inviteName" @click="invite">Share</v-btn>
          </v-col>
        </v-row>
      </v-card-text>
    </v-card>

    <v-card
      class="mb-4"
      title="People with access to your collection"
      prepend-icon="mdi-account-multiple-outline"
    >
      <v-progress-linear v-if="loading" indeterminate color="primary" />
      <v-list v-if="shares.length">
        <v-list-item
          v-for="s in shares"
          :key="s.username"
          :title="s.username"
          :subtitle="`Since ${formatDate(s.created_at)}`"
        >
          <template #append>
            <v-select
              :model-value="s.permission"
              :items="permissionItems"
              density="compact"
              hide-details
              style="width: 11rem"
              class="mr-2"
              @update:model-value="(p: SharePermission) => changePermission(s, p)"
            />
            <v-btn
              icon="mdi-close"
              variant="text"
              :aria-label="`Remove ${s.username}`"
              @click="revoking = s"
            />
          </template>
        </v-list-item>
      </v-list>
      <v-card-text v-else-if="!loading" class="text-medium-emphasis">Nobody yet.</v-card-text>
    </v-card>

    <v-card
      class="mb-4"
      title="Collections shared with you"
      prepend-icon="mdi-share-variant-outline"
    >
      <v-list v-if="incoming.length">
        <v-list-item
          v-for="c in incoming"
          :key="c.owner"
          :title="`${c.owner}'s collection`"
          :subtitle="c.permission === 'write' ? 'Read & write' : 'Read-only'"
          :prepend-icon="c.permission === 'write' ? 'mdi-pencil-outline' : 'mdi-lock-outline'"
        >
          <template #append>
            <v-btn variant="text" @click="leaving = c">Leave</v-btn>
          </template>
        </v-list-item>
      </v-list>
      <v-card-text v-else-if="!loading" class="text-medium-emphasis">None.</v-card-text>
    </v-card>

    <v-card
      v-if="defaultItems.length > 1"
      title="New entries go to"
      prepend-icon="mdi-inbox-arrow-down-outline"
    >
      <v-card-text>
        <p class="text-body-2 text-medium-emphasis mb-3">
          The collection that receives new wines, racks and merchants. Wines placed in a rack always
          join the rack's collection.
        </p>
        <v-select
          v-model="defaultCollection"
          :items="defaultItems"
          label="Default collection"
          hide-details
          @update:model-value="setDefault"
        />
      </v-card-text>
    </v-card>

    <ConfirmDialog
      :model-value="!!revoking"
      title="Remove access?"
      :text="`${revoking?.username} will no longer see your collection.`"
      confirm-label="Remove"
      @update:model-value="(v) => !v && (revoking = null)"
      @confirm="revoke"
    />
    <ConfirmDialog
      :model-value="!!leaving"
      title="Leave collection?"
      :text="`You will no longer see ${leaving?.owner}'s collection. ${leaving?.owner} can share it again.`"
      confirm-label="Leave"
      @update:model-value="(v) => !v && (leaving = null)"
      @confirm="leave"
    />
  </v-container>
</template>
