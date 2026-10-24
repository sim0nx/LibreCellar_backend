import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'
import vuetify from './plugins/vuetify'
import { setUnauthorizedHandler } from './api/client'
import { useAuthStore } from './stores/auth'
import { useCellarStore } from './stores/cellar'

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
