<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { serverReachable } from '@/api/client'
import { bottomInset, usePhone } from '@/composables/layout'
import { newBuildAvailable, useInstall } from '@/composables/pwa'
import { useAuthStore } from '@/stores/auth'
import { useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'

const auth = useAuthStore()
const cellar = useCellarStore()
const notify = useNotifyStore()
const route = useRoute()
const router = useRouter()
const { bottomTabs } = usePhone()
const { installMode, install } = useInstall()

const showShell = computed(() => !route.meta.public && auth.isLoggedIn)
/** A stored login, but no connection to the server yet: nothing can be shown */
const noConnection = computed(() => !route.meta.public && auth.waitingForServer)

const navItems = [
  { title: 'Wines', icon: 'mdi-glass-wine', to: '/wines' },
  { title: 'Cellar', icon: 'mdi-grid', to: '/cellar' },
  { title: 'Scan', icon: 'mdi-barcode-scan', to: '/scan' },
  { title: 'Merchants', icon: 'mdi-storefront-outline', to: '/merchants' },
  { title: 'Statistics', icon: 'mdi-chart-bar', to: '/statistics' },
  { title: 'Grapes', icon: 'mdi-fruit-grapes', to: '/grapes' },
  { title: 'Sharing', icon: 'mdi-account-multiple-outline', to: '/sharing' },
]
// Phones: the first four as tabs, the rest behind "More"
const tabs = navItems.slice(0, 4)
const moreItems = navItems.slice(4)
const moreOpen = ref(false)
/** The tab of the page shown; /wines/<id> belongs to Wines */
const activeTab = computed(
  () => tabs.find((t) => route.path === t.to || route.path.startsWith(`${t.to}/`))?.to ?? 'more',
)

const inset = ref(0)
const installHelpOpen = ref(false)
function installApp() {
  if (installMode.value === 'manual') installHelpOpen.value = true
  else install()
}

const updateReady = ref(false)
const reloadPage = () => window.location.reload()

/** Installed apps stay open in the background for days: catch up when they come back. */
const STALE_AFTER_MS = 5 * 60_000
async function onVisible() {
  if (document.visibilityState !== 'visible' || !auth.isLoggedIn) return
  if (cellar.loadedAt && Date.now() - cellar.loadedAt > STALE_AFTER_MS) cellar.reload()
  if (await newBuildAvailable()) updateReady.value = true
}
onMounted(() => {
  inset.value = bottomInset()
  document.addEventListener('visibilitychange', onVisible)
})
onBeforeUnmount(() => document.removeEventListener('visibilitychange', onVisible))

async function logout() {
  await auth.logout().catch(() => undefined)
  cellar.clear()
  router.push({ name: 'login' })
}
</script>

<template>
  <v-app>
    <template v-if="showShell">
      <v-navigation-drawer v-if="!bottomTabs" permanent>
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
        <v-app-bar-title>{{ route.meta.title }}</v-app-bar-title>
        <v-btn
          icon="mdi-refresh"
          aria-label="Reload from server"
          :loading="cellar.loading"
          @click="cellar.reload()"
        />
        <v-menu>
          <template #activator="{ props }">
            <v-btn
              v-bind="props"
              prepend-icon="mdi-account-circle"
              class="text-none"
              aria-label="Account"
            >
              <span class="d-none d-sm-inline">{{ auth.displayName }}</span>
            </v-btn>
          </template>
          <v-list density="compact">
            <v-list-item to="/profile" prepend-icon="mdi-account-edit-outline" title="Profile" />
            <v-list-item
              v-if="installMode"
              prepend-icon="mdi-cellphone-arrow-down"
              title="Install app"
              @click="installApp"
            />
            <v-list-item prepend-icon="mdi-logout" title="Log out" @click="logout" />
          </v-list>
        </v-menu>
      </v-app-bar>

      <!-- The page shown decides the active tab; the empty handler keeps Vuetify from changing it -->
      <v-bottom-navigation
        v-if="bottomTabs"
        :model-value="activeTab"
        @update:model-value="() => undefined"
        :height="56 + inset"
        :style="{ paddingBottom: `${inset}px` }"
        color="primary"
        grow
        mandatory
        aria-label="Main navigation"
      >
        <v-btn v-for="tab in tabs" :key="tab.to" :value="tab.to" @click="router.push(tab.to)">
          <v-icon :icon="tab.icon" />
          <span>{{ tab.title }}</span>
        </v-btn>
        <v-btn value="more" aria-haspopup="menu" @click="moreOpen = true">
          <v-icon icon="mdi-dots-horizontal" />
          <span>More</span>
        </v-btn>
      </v-bottom-navigation>
      <v-bottom-sheet v-model="moreOpen">
        <v-list nav class="rounded-t-lg" :style="{ paddingBottom: `${8 + inset}px` }">
          <v-list-item
            v-for="item in moreItems"
            :key="item.to"
            :to="item.to"
            :prepend-icon="item.icon"
            :title="item.title"
            @click="moreOpen = false"
          />
          <v-list-item
            v-if="auth.isAdmin"
            to="/admin/users"
            prepend-icon="mdi-shield-account-outline"
            title="Users"
            @click="moreOpen = false"
          />
          <v-list-item
            to="/profile"
            prepend-icon="mdi-account-edit-outline"
            title="Profile"
            @click="moreOpen = false"
          />
          <v-list-item
            v-if="installMode"
            prepend-icon="mdi-cellphone-arrow-down"
            title="Install app"
            @click="((moreOpen = false), installApp())"
          />
        </v-list>
      </v-bottom-sheet>
    </template>

    <v-main>
      <v-empty-state
        v-if="noConnection"
        icon="mdi-lan-disconnect"
        title="Can't reach your cellar"
        text="The LibreCellar server is not answering. Check your connection, or whether the server is running."
        action-text="Retry"
        @click:action="reloadPage"
      />
      <template v-else>
        <v-banner
          v-if="showShell && !serverReachable"
          icon="mdi-lan-disconnect"
          color="error"
          lines="one"
          text="The server is not reachable. What you see may be out of date."
          role="alert"
        >
          <template #actions>
            <v-btn :loading="cellar.loading" @click="cellar.reload()">Retry</v-btn>
          </template>
        </v-banner>
        <router-view />
      </template>
    </v-main>

    <v-dialog v-model="installHelpOpen" max-width="420">
      <v-card title="Install LibreCellar">
        <v-list density="comfortable">
          <v-list-item
            prepend-icon="mdi-export-variant"
            title="Tap Share"
            subtitle="In the browser's toolbar"
          />
          <v-list-item
            prepend-icon="mdi-plus-box-outline"
            title="Choose “Add to Home Screen”"
            subtitle="You may have to scroll down"
          />
        </v-list>
        <v-card-actions
          ><v-spacer /><v-btn @click="installHelpOpen = false">OK</v-btn></v-card-actions
        >
      </v-card>
    </v-dialog>

    <v-snackbar v-model="updateReady" :timeout="-1" location="top">
      LibreCellar was updated on the server.
      <template #actions>
        <v-btn color="primary" @click="reloadPage">Reload</v-btn>
        <v-btn icon="mdi-close" size="small" aria-label="Later" @click="updateReady = false" />
      </template>
    </v-snackbar>
    <v-snackbar-queue
      v-model="notify.queue"
      :location="bottomTabs ? 'top' : 'bottom'"
      timeout="5000"
      closable
    />
  </v-app>
</template>

<style>
/* Five tabs must fit on the narrowest phones; Vuetify's minimum is 80px each */
.v-bottom-navigation .v-btn {
  min-width: 0 !important;
  padding-inline: 4px;
}
/* Installed on a phone with a notch, in landscape: keep content clear of it */
.v-main .v-container {
  padding-left: max(16px, env(safe-area-inset-left)) !important;
  padding-right: max(16px, env(safe-area-inset-right)) !important;
}
</style>
