import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { authApi, profileApi } from '@/api'
import { ApiError, getToken, setToken } from '@/api/client'
import type { LoginResponse, UserInfo } from '@/api/types'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<UserInfo | null>(null)
  const token = ref<string | null>(getToken())

  const isLoggedIn = computed(() => token.value !== null && user.value !== null)
  /** There is a stored login, but the server could not confirm it yet. */
  const waitingForServer = computed(() => token.value !== null && user.value === null)
  const isAdmin = computed(() => user.value?.is_admin === true)
  const displayName = computed(() => {
    const u = user.value
    if (!u) return ''
    const full = [u.first_name, u.last_name].filter(Boolean).join(' ')
    return full || u.username
  })

  async function login(username: string, password: string) {
    adopt(await authApi.login(username, password))
  }

  /** Takes over a new session from any kind of login. */
  function adopt(resp: LoginResponse) {
    setToken(resp.token)
    token.value = resp.token
    user.value = resp.user
  }

  /**
   * Restores a stored login on page load; false if there is none or it expired. When the server
   * cannot be reached the login is kept (true), but `user` stays empty: see `waitingForServer`.
   */
  async function restore(): Promise<boolean> {
    if (!token.value) return false
    if (user.value) return true
    try {
      user.value = await profileApi.me()
      return true
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 401) return true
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
    waitingForServer,
    isAdmin,
    displayName,
    login,
    adopt,
    restore,
    refresh,
    setDefaultLocation,
    forget,
    logout,
  }
})
