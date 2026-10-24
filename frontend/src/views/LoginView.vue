<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const username = ref('')
const password = ref('')
const showPassword = ref(false)
const busy = ref(false)
const error = ref<string | null>(null)

async function submit() {
  if (!username.value || !password.value) return
  busy.value = true
  error.value = null
  try {
    await auth.login(username.value.trim(), password.value)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/wines'
    router.replace(redirect.startsWith('/') ? redirect : '/wines')
  } catch (err) {
    error.value =
      err instanceof ApiError && err.status === 401
        ? 'Wrong username or password'
        : String((err as Error).message)
  } finally {
    busy.value = false
  }
}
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
              <v-alert
                v-if="error"
                type="error"
                variant="tonal"
                density="compact"
                class="mb-4"
                :text="error"
              />
              <v-btn type="submit" color="primary" size="large" block :loading="busy">Log in</v-btn>
            </v-form>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>
  </v-container>
</template>
