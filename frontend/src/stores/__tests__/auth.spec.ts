import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { getToken, serverReachable, setToken } from '@/api/client'
import { useAuthStore } from '../auth'

describe('restoring a login', () => {
  beforeEach(() => {
    setToken('stored')
    setActivePinia(createPinia())
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setToken(null)
  })

  it('keeps the login while the server is unreachable', async () => {
    vi.stubGlobal('fetch', async () => {
      throw new TypeError('Failed to fetch')
    })
    const auth = useAuthStore()
    expect(await auth.restore()).toBe(true)
    expect(auth.waitingForServer).toBe(true)
    expect(auth.isLoggedIn).toBe(false)
    expect(getToken()).toBe('stored')
    expect(serverReachable.value).toBe(false)

    vi.stubGlobal('fetch', async () => Response.json({ username: 'alice' }))
    expect(await auth.restore()).toBe(true)
    expect(auth.isLoggedIn).toBe(true)
    expect(serverReachable.value).toBe(true)
  })

  it('forgets a login the server rejects', async () => {
    vi.stubGlobal('fetch', async () => new Response('{}', { status: 401 }))
    const auth = useAuthStore()
    expect(await auth.restore()).toBe(false)
    expect(getToken()).toBeNull()
  })
})
