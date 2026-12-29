import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'
import vuetify from './plugins/vuetify'
import { setUnauthorizedHandler } from './api/client'
import { setupPwa } from './composables/pwa'
import { useAuthStore } from './stores/auth'
import { useCellarStore } from './stores/cellar'

setupPwa()

// A page of an older build is gone from the server after an update: load the new build, but not
// again and again should that not help
window.addEventListener('vite:preloadError', (event) => {
  const last = Number(sessionStorage.getItem('librecellar.reloaded') ?? 0)
  if (Date.now() - last < 30_000) return
  sessionStorage.setItem('librecellar.reloaded', String(Date.now()))
  event.preventDefault()
  window.location.reload()
})

const app = createApp(App)

app.use(createPinia())
app.use(router)
app.use(vuetify)

// The stored login was rejected (expired, revoked or account disabled): back to the login page
setUnauthorizedHandler(() => {
  useAuthStore().forget()
  useCellarStore().clear()
  const current = router.currentRoute.value
  if (!current.meta.public) router.push({ name: 'login', query: { redirect: current.fullPath } })
})

app.mount('#app')
