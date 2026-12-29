<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { authApi, profileApi } from '@/api'
import ApiKeysCard from '@/components/ApiKeysCard.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'
import { formatDateTime } from '@/utils/format'
import { emailRule, passwordRules } from '@/utils/validation'

const auth = useAuthStore()
const cellar = useCellarStore()
const notify = useNotifyStore()
const router = useRouter()

type FormRef = { validate: () => Promise<{ valid: boolean }>; reset: () => void } | null

// --- Personal details ---
const details = ref({ first_name: '', last_name: '', email: '' })
const detailsRef = ref<FormRef>(null)
const savingDetails = ref(false)
watch(
  () => auth.user,
  (u) => {
    details.value = {
      first_name: u?.first_name ?? '',
      last_name: u?.last_name ?? '',
      email: u?.email ?? '',
    }
  },
  { immediate: true },
)

async function saveDetails() {
  if (!(await detailsRef.value?.validate())?.valid) return
  savingDetails.value = true
  try {
    auth.user = await profileApi.update({
      first_name: details.value.first_name.trim() || null,
      last_name: details.value.last_name.trim() || null,
      email: details.value.email.trim() || null,
    })
    notify.info('Profile saved')
  } catch (err) {
    notify.error(err, 'Saving the profile failed')
  } finally {
    savingDetails.value = false
  }
}

// --- Default rack ---
onMounted(() => cellar.ensureLoaded())
const NO_RACK = ''
const rackItems = computed(() => [
  { title: 'None (the first rack)', value: NO_RACK },
  ...cellar.racks.map((r) => ({
    title: r.owner && r.owner !== auth.user?.username ? `${r.name} (${r.owner})` : r.name,
    value: r.id,
  })),
])
const defaultRack = ref(auth.user?.default_location ?? NO_RACK)
watch(
  () => auth.user?.default_location,
  (v) => (defaultRack.value = v ?? NO_RACK),
)
async function setDefaultRack(id: string) {
  if (id === (auth.user?.default_location ?? NO_RACK)) return
  try {
    await auth.setDefaultLocation(id || null)
    notify.info(id ? 'Default rack changed' : 'Default rack cleared')
  } catch (err) {
    notify.error(err, 'Changing the default rack failed')
    defaultRack.value = auth.user?.default_location ?? NO_RACK
  }
}

// --- Password ---
const passwords = ref({ current: '', next: '', repeat: '' })
const passwordRef = ref<FormRef>(null)
const savingPassword = ref(false)
const repeatRule = (v: string) => v === passwords.value.next || 'Passwords do not match'

async function changePassword() {
  if (!(await passwordRef.value?.validate())?.valid) return
  savingPassword.value = true
  try {
    const first = !auth.user?.has_password
    await profileApi.changePassword(first ? null : passwords.value.current, passwords.value.next)
    passwordRef.value?.reset()
    notify.info(
      first
        ? 'Password set. You can log in with it too, also in the Android app.'
        : 'Password changed. Use the new password in the Android app too.',
    )
    await auth.refresh()
  } catch (err) {
    notify.error(err, 'Changing the password failed')
  } finally {
    savingPassword.value = false
  }
}

// --- Single sign-on ---
const oidcName = ref<string | null>(null)
onMounted(async () => {
  oidcName.value = (await authApi.methods().catch(() => null))?.oidc?.name ?? null
})
const disconnectOpen = ref(false)
const disconnecting = ref(false)
async function disconnect() {
  disconnecting.value = true
  try {
    await profileApi.disconnectOidc()
    await auth.refresh()
    disconnectOpen.value = false
    notify.info('Disconnected')
  } catch (err) {
    notify.error(err, 'Disconnecting failed')
  } finally {
    disconnecting.value = false
  }
}

// --- Delete account ---
const deleteOpen = ref(false)
const deletePassword = ref('')
const deleting = ref(false)

function openDelete() {
  deletePassword.value = ''
  deleteOpen.value = true
}

async function deleteAccount() {
  deleting.value = true
  try {
    await profileApi.deleteAccount(auth.user?.has_password ? deletePassword.value : null)
    auth.forget()
    cellar.clear()
    router.replace({ name: 'login' })
    notify.info('Your account and all its data were deleted')
  } catch (err) {
    notify.error(err, 'Deleting the account failed')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <v-container class="pa-4" style="max-width: 760px">
    <div class="text-h5 mb-1">Profile</div>
    <div class="text-body-2 text-medium-emphasis mb-4">
      Signed in as <strong>{{ auth.user?.username }}</strong>
      <v-chip v-if="auth.isAdmin" size="x-small" color="primary" class="ml-1">Admin</v-chip>
    </div>

    <v-card class="mb-4" title="Personal details" prepend-icon="mdi-account-outline">
      <v-card-text>
        <v-form ref="detailsRef" @submit.prevent="saveDetails">
          <v-row dense>
            <v-col cols="12" sm="6"
              ><v-text-field
                v-model="details.first_name"
                label="First name"
                autocomplete="given-name"
            /></v-col>
            <v-col cols="12" sm="6"
              ><v-text-field
                v-model="details.last_name"
                label="Last name"
                autocomplete="family-name"
            /></v-col>
            <v-col cols="12"
              ><v-text-field
                v-model="details.email"
                label="E-mail"
                type="email"
                autocomplete="email"
                :rules="[emailRule]"
            /></v-col>
          </v-row>
          <div class="d-flex flex-wrap align-center ga-2">
            <div class="text-caption text-medium-emphasis">
              Member since {{ formatDateTime(auth.user?.created_at) }} · last active
              {{ formatDateTime(auth.user?.last_activity_at) }}
            </div>
            <v-spacer />
            <v-btn type="submit" color="primary" :loading="savingDetails">Save</v-btn>
          </div>
        </v-form>
      </v-card-text>
    </v-card>

    <v-card class="mb-4" title="Cellar" prepend-icon="mdi-grid">
      <v-card-text>
        <p class="text-body-2 text-medium-emphasis mb-3">
          The rack the cellar opens with, in the web app and the Android app. You can also star a
          rack in the cellar.
        </p>
        <v-select
          v-model="defaultRack"
          :items="rackItems"
          label="Default rack"
          hide-details
          @update:model-value="setDefaultRack"
        />
      </v-card-text>
    </v-card>

    <v-card class="mb-4" title="Password" prepend-icon="mdi-lock-outline">
      <v-card-text>
        <v-form ref="passwordRef" @submit.prevent="changePassword">
          <p v-if="!auth.user?.has_password" class="mb-3">
            You have no password yet. Set one to log in without single sign-on, for example in the
            Android app.
          </p>
          <v-text-field
            v-else
            v-model="passwords.current"
            label="Current password"
            type="password"
            autocomplete="current-password"
            :rules="[(v: string) => !!v || 'Required']"
          />
          <v-row dense>
            <v-col cols="12" sm="6">
              <v-text-field
                v-model="passwords.next"
                label="New password"
                type="password"
                autocomplete="new-password"
                :rules="passwordRules"
              />
            </v-col>
            <v-col cols="12" sm="6">
              <v-text-field
                v-model="passwords.repeat"
                label="Repeat new password"
                type="password"
                autocomplete="new-password"
                :rules="[repeatRule]"
              />
            </v-col>
          </v-row>
          <div class="d-flex">
            <v-spacer /><v-btn type="submit" color="primary" :loading="savingPassword">{{
              auth.user?.has_password ? 'Change password' : 'Set password'
            }}</v-btn>
          </div>
        </v-form>
      </v-card-text>
    </v-card>

    <v-card
      v-if="oidcName || auth.user?.oidc_connected"
      class="mb-4"
      :title="oidcName ?? 'Single sign-on'"
      prepend-icon="mdi-shield-key-outline"
    >
      <v-card-text v-if="auth.user?.oidc_connected" class="d-flex flex-wrap align-center ga-3">
        <span class="flex-grow-1">
          Your account is connected.
          <template v-if="!auth.user.has_password">
            It is your only way to log in; set a password to be able to disconnect it.
          </template>
        </span>
        <v-btn v-if="auth.user.has_password" variant="tonal" @click="disconnectOpen = true"
          >Disconnect</v-btn
        >
      </v-card-text>
      <v-card-text v-else>
        Not connected. Log out and choose “Log in with {{ oidcName }}”: if it knows the e-mail
        address in your profile, you can connect both with your password.
      </v-card-text>
    </v-card>

    <ApiKeysCard class="mb-4" />

    <v-card
      variant="outlined"
      color="error"
      title="Delete account"
      prepend-icon="mdi-account-remove-outline"
    >
      <v-card-text class="text-high-emphasis">
        Deletes your account and everything related to it: your wines, racks, merchants, pictures
        and all sharing. This cannot be undone.
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn color="error" variant="flat" @click="openDelete">Delete my account</v-btn>
      </v-card-actions>
    </v-card>

    <ConfirmDialog
      v-model="disconnectOpen"
      title="Disconnect single sign-on?"
      text="You can then log in with your username and password only."
      confirm-label="Disconnect"
      :busy="disconnecting"
      @confirm="disconnect"
    />
    <v-dialog v-model="deleteOpen" max-width="480">
      <v-card title="Delete your account?">
        <v-card-text>
          <p class="mb-3">
            Everything in your collection will be deleted permanently.
            <template v-if="auth.user?.has_password">Enter your password to confirm.</template>
          </p>
          <v-text-field
            v-if="auth.user?.has_password"
            v-model="deletePassword"
            label="Password"
            type="password"
            autocomplete="current-password"
            autofocus
          />
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn @click="deleteOpen = false">Cancel</v-btn>
          <v-btn
            color="error"
            variant="flat"
            :disabled="auth.user?.has_password && !deletePassword"
            :loading="deleting"
            @click="deleteAccount"
          >
            Delete permanently
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </v-container>
</template>
