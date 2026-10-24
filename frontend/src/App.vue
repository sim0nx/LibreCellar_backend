<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useDisplay } from 'vuetify'

import { useAuthStore } from '@/stores/auth'
import { useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'

const auth = useAuthStore()
const cellar = useCellarStore()
const notify = useNotifyStore()
const route = useRoute()
const router = useRouter()
const { mdAndUp } = useDisplay()

const drawer = ref<boolean | null>(null)
const showShell = computed(() => !route.meta.public && auth.isLoggedIn)

const navItems = [
  { title: 'Wines', icon: 'mdi-glass-wine', to: '/wines' },
  { title: 'Cellar', icon: 'mdi-grid', to: '/cellar' },
  { title: 'Merchants', icon: 'mdi-storefront-outline', to: '/merchants' },
  { title: 'Statistics', icon: 'mdi-chart-bar', to: '/statistics' },
  { title: 'Grapes', icon: 'mdi-fruit-grapes', to: '/grapes' },
  { title: 'Sharing', icon: 'mdi-account-multiple-outline', to: '/sharing' },
]

async function logout() {
  await auth.logout().catch(() => undefined)
  cellar.clear()
  router.push({ name: 'login' })
}
</script>

<template>
  <v-app>
    <template v-if="showShell">
      <v-navigation-drawer v-model="drawer" :permanent="mdAndUp">
        <v-list-item
          class="py-4"
          prepend-icon="mdi-bottle-wine"
          title="LibreCellar"
          subtitle="Wine cellar"
        />
        <v-divider />
        <v-list nav density="comfortable">
          <v-list-item
            v-for="item in navItems"
            :key="item.to"
            :to="item.to"
            :prepend-icon="item.icon"
            :title="item.title"
          />
          <template v-if="auth.isAdmin">
            <v-list-subheader>Administration</v-list-subheader>
            <v-list-item
              to="/admin/users"
              prepend-icon="mdi-shield-account-outline"
              title="Users"
            />
          </template>
        </v-list>
      </v-navigation-drawer>

      <v-app-bar flat border="b">
        <v-app-bar-nav-icon v-if="!mdAndUp" aria-label="Menu" @click="drawer = !drawer" />
        <v-app-bar-title>{{ route.meta.title }}</v-app-bar-title>
        <v-btn
          icon="mdi-refresh"
          aria-label="Reload from server"
          :loading="cellar.loading"
          @click="cellar.reload()"
        />
        <v-menu>
          <template #activator="{ props }">
            <v-btn v-bind="props" prepend-icon="mdi-account-circle" class="text-none">
              <span class="d-none d-sm-inline">{{ auth.displayName }}</span>
            </v-btn>
          </template>
          <v-list density="compact">
            <v-list-item to="/profile" prepend-icon="mdi-account-edit-outline" title="Profile" />
            <v-list-item prepend-icon="mdi-logout" title="Log out" @click="logout" />
          </v-list>
        </v-menu>
      </v-app-bar>
    </template>

    <v-main>
      <router-view />
    </v-main>

    <v-snackbar-queue v-model="notify.queue" location="bottom" timeout="5000" closable />
  </v-app>
</template>
