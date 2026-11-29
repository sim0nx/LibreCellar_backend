import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { authApi, profileApi } from '@/api'
import { getToken, setToken } from '@/api/client'
import type { UserInfo } from '@/api/types'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<UserInfo | null>(null)
  const token = ref<string | null>(getToken())

  const isLoggedIn = computed(() => token.value !== null && user.value !== null)
  const isAdmin = computed(() => user.value?.is_admin === true)
  const displayName = computed(() => {
    const u = user.value
    if (!u) return ''
    const full = [u.first_name, u.last_name].filter(Boolean).join(' ')
    return full || u.username
  })

  async function login(username: string, password: string) {
    const resp = await authApi.login(username, password)
    setToken(resp.token)
    token.value = resp.token
    user.value = resp.user
  }

  /** Restores a stored login on page load; false if there is none or it expired. */
  async function restore(): Promise<boolean> {
    if (!token.value) return false
    if (user.value) return true
    try {
      user.value = await profileApi.me()
      return true
    } catch {
      forget()
      return false
    }
  }

  async function refresh() {
    user.value = await profileApi.me()
  }

  /** Chooses the rack the cellar opens with; null clears the choice. */
  async function setDefaultLocation(locationId: string | null) {
    user.value = await profileApi.setDefaultLocation(locationId)
  }

  function forget() {
    setToken(null)
    token.value = null
    user.value = null
  }

  async function logout() {
    try {
      await authApi.logout()
    } finally {
      forget()
    }
  }

  return {
    user,
    token,
    isLoggedIn,
    isAdmin,
    displayName,
    login,
    restore,
    refresh,
    setDefaultLocation,
    forget,
    logout,
  }
})
