<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { authApi } from '@/api'
import { ApiError } from '@/api/client'
import type { OidcResult } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { localPath } from '@/utils/redirect'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const username = ref('')
const password = ref('')
const showPassword = ref(false)
const busy = ref(false)
const error = ref<string | null>(null)

const openApp = (redirect: unknown) => router.replace(localPath(redirect))

async function submit() {
  if (!username.value || !password.value) return
  busy.value = true
  error.value = null
  try {
    await auth.login(username.value.trim(), password.value)
    openApp(route.query.redirect)
  } catch (err) {
    error.value =
      err instanceof ApiError && err.status === 401
        ? 'Wrong username or password'
        : String((err as Error).message)
  } finally {
    busy.value = false
  }
}

// --- Single sign-on (backend/sso.py): the browser goes to the provider and returns here ---
const REDIRECT_KEY = 'librecellar.oidc_redirect'
const ERRORS: Record<string, string> = {
  provider_unavailable: 'The login provider is not reachable. Try again later.',
  provider_denied: 'The login was cancelled or refused by the provider.',
  invalid_state: 'The login took too long or was started elsewhere. Please try again.',
}
const oidcName = ref<string | null>(null)
/** What the page asks or tells after coming back; null: the normal login form */
const outcome = ref<OidcResult | null>(null)
const linkPassword = ref('')

const notice = computed(() =>
  outcome.value?.status === 'pending'
    ? 'Your account was created and waits for approval. An administrator has to enable it, then you can log in.'
    : outcome.value?.status === 'disabled'
      ? 'Your account is disabled. Please ask your administrator.'
      : null,
)

function startOidc() {
  sessionStorage.setItem(REDIRECT_KEY, localPath(route.query.redirect))
  busy.value = true
  window.location.assign('/api/auth/oidc/login')
}

async function continueOidc(step: () => Promise<OidcResult>) {
  busy.value = true
  error.value = null
  try {
    const result = await step()
    if (result.login) {
      auth.adopt(result.login)
      const redirect = sessionStorage.getItem(REDIRECT_KEY)
      sessionStorage.removeItem(REDIRECT_KEY)
      openApp(redirect)
      return
    }
    outcome.value = result
  } catch (err) {
    error.value = String((err as Error).message)
    linkPassword.value = ''
    // Expired or too many attempts: only a new login helps
    if (err instanceof ApiError && [410, 429].includes(err.status)) outcome.value = null
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  const { oidc, oidc_error: oidcError, ...query } = route.query
  // Reloading the page later must not repeat this
  if (oidc || oidcError) await router.replace({ query })
  if (typeof oidcError === 'string') {
    error.value = ERRORS[oidcError] ?? 'The login failed. The server log has the details.'
  }
  if (oidc) await continueOidc(authApi.oidcFinish)
  oidcName.value = (await authApi.methods().catch(() => null))?.oidc?.name ?? null
})
</script>

<template>
  <v-container class="fill-height" fluid>
    <v-row justify="center" align="center">
      <v-col cols="12" sm="8" md="5" lg="4">
        <v-card class="pa-4" elevation="4">
          <v-card-item class="text-center">
            <v-icon icon="mdi-bottle-wine" size="48" color="primary" />
            <v-card-title class="text-h5 mt-2">LibreCellar</v-card-title>
            <v-card-subtitle>Log in to your wine cellar</v-card-subtitle>
          </v-card-item>
          <v-card-text>
            <v-alert
              v-if="error"
              type="error"
              variant="tonal"
              density="compact"
              class="mb-4"
              :text="error"
            />

            <template v-if="notice">
              <v-alert
                :type="outcome?.status === 'pending' ? 'info' : 'warning'"
                variant="tonal"
                class="mb-4"
                :text="notice"
              />
              <v-btn variant="tonal" block @click="outcome = null">Back to login</v-btn>
            </template>

            <v-form
              v-else-if="outcome?.status === 'link'"
              @submit.prevent="linkPassword && continueOidc(() => authApi.oidcLink(linkPassword))"
            >
              <p class="mb-4">
                There is already an account with the e-mail address
                <strong>{{ outcome.email }}</strong>. If it is yours, enter its LibreCellar password
                once to connect it.
              </p>
              <v-text-field
                v-model="linkPassword"
                label="LibreCellar password"
                type="password"
                prepend-inner-icon="mdi-lock"
                autocomplete="current-password"
                autofocus
              />
              <v-btn
                type="submit"
                color="primary"
                size="large"
                block
                :loading="busy"
                :disabled="!linkPassword"
                >Connect and log in</v-btn
              >
              <v-btn
                variant="text"
                block
                class="mt-2"
                :disabled="busy"
                @click="continueOidc(authApi.oidcNewAccount)"
                >Not my account, create a new one</v-btn
              >
            </v-form>

            <template v-else>
              <v-form @submit.prevent="submit">
                <v-text-field
                  v-model="username"
                  label="Username"
                  prepend-inner-icon="mdi-account"
                  autocomplete="username"
                  autofocus
                />
                <v-text-field
                  v-model="password"
                  label="Password"
                  prepend-inner-icon="mdi-lock"
                  :type="showPassword ? 'text' : 'password'"
                  :append-inner-icon="showPassword ? 'mdi-eye-off' : 'mdi-eye'"
                  autocomplete="current-password"
                  @click:append-inner="showPassword = !showPassword"
                />
                <v-btn type="submit" color="primary" size="large" block :loading="busy"
                  >Log in</v-btn
                >
              </v-form>
              <template v-if="oidcName">
                <div class="d-flex align-center ga-3 my-4 text-medium-emphasis">
                  <v-divider /><span>or</span><v-divider />
                </div>
                <v-btn
                  variant="outlined"
                  size="large"
                  block
                  prepend-icon="mdi-shield-key-outline"
                  :disabled="busy"
                  @click="startOidc"
                  >Log in with {{ oidcName }}</v-btn
                >
              </template>
            </template>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>
  </v-container>
</template>
