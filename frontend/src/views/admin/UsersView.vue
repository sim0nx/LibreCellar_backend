<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { adminApi } from '@/api'
import type { AdminUser } from '@/api/types'
import { usePhone } from '@/composables/layout'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { useNotifyStore } from '@/stores/notify'
import { formatDateTime } from '@/utils/format'
import { emailRule, passwordRules, usernameRules } from '@/utils/validation'

const { phone } = usePhone()
const auth = useAuthStore()
const notify = useNotifyStore()

type FormRef = { validate: () => Promise<{ valid: boolean }> } | null

const users = ref<AdminUser[]>([])
const loading = ref(false)
const search = ref('')
const busy = ref(false)

async function load() {
  loading.value = true
  try {
    users.value = await adminApi.users()
  } catch (err) {
    notify.error(err, 'Loading users failed')
  } finally {
    loading.value = false
  }
}
onMounted(load)

const totals = computed(() =>
  users.value.reduce(
    (t, u) => ({
      bottles: t.bottles + u.stats.bottles,
      racks: t.racks + u.stats.racks,
      merchants: t.merchants + u.stats.merchants,
    }),
    { bottles: 0, racks: 0, merchants: 0 },
  ),
)

const headers = [
  { title: 'User', key: 'username' },
  { title: 'E-mail', key: 'email' },
  { title: 'Bottles', key: 'stats.bottles', align: 'end' as const },
  { title: 'Wines', key: 'stats.wines', align: 'end' as const },
  { title: 'Racks', key: 'stats.racks', align: 'end' as const },
  { title: 'Merchants', key: 'stats.merchants', align: 'end' as const },
  { title: 'Created', key: 'created_at' },
  { title: 'Last activity', key: 'last_activity_at' },
  { title: '', key: 'actions', sortable: false, align: 'end' as const },
]

const fullName = (u: AdminUser) => [u.first_name, u.last_name].filter(Boolean).join(' ')

// --- New accounts from single sign-on wait here ---
const waiting = computed(() => users.value.filter((u) => u.awaiting_approval))
async function approve(user: AdminUser) {
  busy.value = true
  try {
    await adminApi.update(user.username, {
      first_name: user.first_name,
      last_name: user.last_name,
      email: user.email,
      is_admin: user.is_admin,
      is_active: true,
    })
    notify.info(`${user.username} can log in now`)
    await load()
  } catch (err) {
    notify.error(err, 'Enabling the account failed')
  } finally {
    busy.value = false
  }
}

// --- Create / edit ---
const formOpen = ref(false)
const editing = ref<AdminUser | null>(null)
const formRef = ref<FormRef>(null)
const form = ref({
  username: '',
  password: '',
  first_name: '',
  last_name: '',
  email: '',
  is_admin: false,
  is_active: true,
})

function openForm(user: AdminUser | null) {
  editing.value = user
  form.value = {
    username: user?.username ?? '',
    password: '',
    first_name: user?.first_name ?? '',
    last_name: user?.last_name ?? '',
    email: user?.email ?? '',
    is_admin: user?.is_admin ?? false,
    is_active: user?.is_active ?? true,
  }
  formOpen.value = true
}

async function save() {
  if (!(await formRef.value?.validate())?.valid) return
  const f = form.value
  const profile = {
    first_name: f.first_name.trim() || null,
    last_name: f.last_name.trim() || null,
    email: f.email.trim() || null,
  }
  busy.value = true
  try {
    if (editing.value) {
      await adminApi.update(editing.value.username, {
        ...profile,
        is_admin: f.is_admin,
        is_active: f.is_active,
      })
      notify.info(`Saved ${editing.value.username}`)
      if (editing.value.username === auth.user?.username) await auth.refresh()
    } else {
      await adminApi.create({
        ...profile,
        username: f.username.trim(),
        password: f.password,
        is_admin: f.is_admin,
      })
      notify.info(`Created ${f.username.trim()}`)
    }
    formOpen.value = false
    await load()
  } catch (err) {
    notify.error(err, 'Saving the user failed')
  } finally {
    busy.value = false
  }
}

// --- Reset password (to a password the admin enters) ---
const resetting = ref<AdminUser | null>(null)
const resetRef = ref<FormRef>(null)
const newPassword = ref('')

function openReset(user: AdminUser) {
  newPassword.value = ''
  resetting.value = user
}

async function resetPassword() {
  if (!resetting.value || !(await resetRef.value?.validate())?.valid) return
  busy.value = true
  try {
    await adminApi.resetPassword(resetting.value.username, newPassword.value)
    notify.info(
      `Password of ${resetting.value.username} reset; their logins ended and their API keys were deleted`,
    )
    resetting.value = null
  } catch (err) {
    notify.error(err, 'Resetting the password failed')
  } finally {
    busy.value = false
  }
}

// --- Delete ---
const deleting = ref<AdminUser | null>(null)
async function remove() {
  const user = deleting.value
  if (!user) return
  busy.value = true
  try {
    await adminApi.remove(user.username)
    notify.info(`Deleted ${user.username} and all their data`)
    deleting.value = null
    await load()
  } catch (err) {
    notify.error(err, 'Deleting the user failed')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <v-container fluid class="pa-4">
    <div class="d-flex flex-wrap align-center ga-3 mb-3">
      <div>
        <div class="text-h5">Users</div>
        <div class="text-body-2 text-medium-emphasis">
          {{ users.length }} users · {{ totals.bottles }} bottles · {{ totals.racks }} racks ·
          {{ totals.merchants }} merchants
        </div>
      </div>
      <v-spacer />
      <v-btn color="primary" prepend-icon="mdi-account-plus" @click="openForm(null)"
        >Add user</v-btn
      >
    </div>

    <v-card
      v-if="waiting.length"
      class="mb-3 waiting"
      prepend-icon="mdi-account-clock-outline"
      title="Waiting for approval"
    >
      <v-card-text class="pb-0">
        New accounts from single sign-on. Enable the people you know, delete the others.
      </v-card-text>
      <v-list>
        <v-list-item
          v-for="u in waiting"
          :key="u.username"
          :title="[u.username, fullName(u)].filter(Boolean).join(' · ')"
          :subtitle="`${u.email ?? 'no verified e-mail'} · since ${formatDateTime(u.created_at)}`"
        >
          <template #append>
            <v-btn color="primary" variant="flat" size="small" :loading="busy" @click="approve(u)"
              >Enable</v-btn
            >
            <v-btn
              icon="mdi-delete-outline"
              variant="text"
              size="small"
              color="error"
              :aria-label="`Delete ${u.username}`"
              @click="deleting = u"
            />
          </template>
        </v-list-item>
      </v-list>
    </v-card>

    <v-text-field
      v-model="search"
      prepend-inner-icon="mdi-magnify"
      label="Search users"
      clearable
      hide-details
      class="mb-3"
    />

    <v-data-table
      :headers="headers"
      :items="users"
      :search="search"
      :loading="loading"
      item-value="username"
      density="comfortable"
      :sort-by="[{ key: 'username', order: 'asc' }]"
    >
      <template #[`item.username`]="{ item }">
        <div class="font-weight-medium">
          {{ item.username }}
          <v-chip v-if="item.is_admin" size="x-small" color="primary" class="ml-1">Admin</v-chip>
          <v-chip
            v-if="!item.is_active"
            size="x-small"
            :color="item.awaiting_approval ? 'warning' : 'error'"
            variant="outlined"
            class="ml-1"
            >{{ item.awaiting_approval ? 'Waiting' : 'Disabled' }}</v-chip
          >
          <v-icon
            v-if="item.oidc_connected"
            icon="mdi-shield-key-outline"
            size="x-small"
            class="ml-1"
            title="Logs in through single sign-on"
          />
        </div>
        <div class="text-caption text-medium-emphasis">{{ fullName(item) }}</div>
      </template>
      <template #[`item.created_at`]="{ item }">{{ formatDateTime(item.created_at) }}</template>
      <template #[`item.last_activity_at`]="{ item }">{{
        formatDateTime(item.last_activity_at)
      }}</template>
      <template #[`item.actions`]="{ item }">
        <v-btn
          icon="mdi-pencil"
          size="small"
          variant="text"
          :aria-label="`Edit ${item.username}`"
          @click="openForm(item)"
        />
        <v-btn
          icon="mdi-lock-reset"
          size="small"
          variant="text"
          :aria-label="`Reset password of ${item.username}`"
          @click="openReset(item)"
        />
        <v-btn
          icon="mdi-delete-outline"
          size="small"
          variant="text"
          color="error"
          :disabled="item.username === auth.user?.username"
          :aria-label="`Delete ${item.username}`"
          @click="deleting = item"
        />
      </template>
    </v-data-table>

    <v-dialog :fullscreen="phone" v-model="formOpen" max-width="560">
      <v-card :title="editing ? `Edit ${editing.username}` : 'Add user'">
        <v-card-text>
          <v-form ref="formRef" @submit.prevent="save">
            <template v-if="!editing">
              <v-text-field
                v-model="form.username"
                label="Username *"
                :rules="usernameRules"
                autocomplete="off"
                autofocus
              />
              <v-text-field
                v-model="form.password"
                label="Password *"
                type="password"
                :rules="passwordRules"
                autocomplete="new-password"
              />
            </template>
            <v-row dense>
              <v-col cols="12" sm="6"
                ><v-text-field v-model="form.first_name" label="First name"
              /></v-col>
              <v-col cols="12" sm="6"
                ><v-text-field v-model="form.last_name" label="Last name"
              /></v-col>
            </v-row>
            <v-text-field v-model="form.email" label="E-mail" type="email" :rules="[emailRule]" />
            <v-switch v-model="form.is_admin" label="Administrator" color="primary" hide-details />
            <v-switch
              v-if="editing"
              v-model="form.is_active"
              label="Account enabled"
              color="primary"
              hide-details
            />
            <div v-if="editing" class="text-caption text-medium-emphasis mt-2">
              Created {{ formatDateTime(editing.created_at) }} · last active
              {{ formatDateTime(editing.last_activity_at) }}
            </div>
          </v-form>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn :disabled="busy" @click="formOpen = false">Cancel</v-btn>
          <v-btn color="primary" variant="flat" :loading="busy" @click="save">Save</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog
      :model-value="!!resetting"
      max-width="460"
      @update:model-value="(v: boolean) => !v && (resetting = null)"
    >
      <v-card :title="`Reset password of ${resetting?.username}`">
        <v-card-text>
          <v-form ref="resetRef" @submit.prevent="resetPassword">
            <p class="mb-3 text-body-2">
              Enter the new password and pass it on to the user. Their logins end and their API keys
              are deleted.
            </p>
            <v-text-field
              v-model="newPassword"
              label="New password"
              type="password"
              :rules="passwordRules"
              autocomplete="new-password"
              autofocus
            />
          </v-form>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn @click="resetting = null">Cancel</v-btn>
          <v-btn color="primary" variant="flat" :loading="busy" @click="resetPassword"
            >Reset password</v-btn
          >
        </v-card-actions>
      </v-card>
    </v-dialog>

    <ConfirmDialog
      :model-value="!!deleting"
      title="Delete user?"
      :text="`${deleting?.username} and everything in their collection (${deleting?.stats.wines} wines, ${deleting?.stats.racks} racks, ${deleting?.stats.merchants} merchants, pictures and shares) will be deleted permanently.`"
      :busy="busy"
      @update:model-value="(v) => !v && (deleting = null)"
      @confirm="remove"
    />
  </v-container>
</template>

<style scoped>
.waiting {
  border-left: 4px solid rgb(var(--v-theme-warning));
}
</style>
