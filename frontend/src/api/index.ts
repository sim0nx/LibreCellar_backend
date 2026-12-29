import { api, apiBlob } from './client'
import type {
  ApiKey,
  LoginMethods,
  NewApiKey,
  OidcResult,
  AdminUser,
  CellarLocation,
  Collection,
  Grape,
  InventoryChange,
  LoginResponse,
  ProfileFields,
  Share,
  SharePermission,
  Supplier,
  UserInfo,
  Wine,
} from './types'

/** The backend's largest page size; lists are loaded completely, page by page. */
const PAGE_SIZE = 100

async function allPages<T>(path: string): Promise<T[]> {
  const items: T[] = []
  for (let page = 1; ; page++) {
    const batch = await api<T[]>(path, { query: { page, limit: PAGE_SIZE } })
    items.push(...batch)
    if (batch.length < PAGE_SIZE) return items
  }
}

const enc = encodeURIComponent

export const authApi = {
  login: (username: string, password: string) =>
    api<LoginResponse>('/api/auth/login', { method: 'POST', body: { username, password } }),
  logout: () => api<void>('/api/auth/logout', { method: 'POST' }),
  methods: () => api<LoginMethods>('/api/auth/methods'),
  oidcFinish: () => api<OidcResult>('/api/auth/oidc/finish', { method: 'POST' }),
  oidcLink: (password: string) =>
    api<OidcResult>('/api/auth/oidc/link', { method: 'POST', body: { password } }),
  oidcNewAccount: () => api<OidcResult>('/api/auth/oidc/new-account', { method: 'POST' }),
}

export const profileApi = {
  me: () => api<UserInfo>('/api/me'),
  update: (fields: ProfileFields) => api<UserInfo>('/api/me', { method: 'PUT', body: fields }),
  changePassword: (current_password: string | null, new_password: string) =>
    api<void>('/api/me/password', { method: 'PUT', body: { current_password, new_password } }),
  deleteAccount: (password: string | null) =>
    api<void>('/api/me', { method: 'DELETE', body: { password } }),
  disconnectOidc: () => api<void>('/api/me/oidc', { method: 'DELETE' }),
  setDefaultCollection: (owner: string | null) =>
    api<UserInfo>('/api/me/default-collection', { method: 'PUT', body: { owner } }),
  setDefaultLocation: (location_id: string | null) =>
    api<UserInfo>('/api/me/default-location', { method: 'PUT', body: { location_id } }),
}

export const apiKeysApi = {
  list: () => api<ApiKey[]>('/api/me/api-keys'),
  create: (key: NewApiKey) =>
    api<ApiKey & { key: string }>('/api/me/api-keys', { method: 'POST', body: key }),
  remove: (keyId: string) => api<void>(`/api/me/api-keys/${enc(keyId)}`, { method: 'DELETE' }),
}

export const grapesApi = {
  list: () => api<Grape[]>('/api/me/grapes'),
  save: (grapes: Grape[]) => api<Grape[]>('/api/me/grapes', { method: 'PUT', body: grapes }),
  reset: () => api<void>('/api/me/grapes', { method: 'DELETE' }),
}

export const winesApi = {
  list: () => allPages<Wine>('/api/wines'),
  save: (wine: Wine) => api<Wine>('/api/wines', { method: 'POST', body: wine }),
  update: (wine: Wine) => api<Wine>(`/api/wines/${enc(wine.id)}`, { method: 'PUT', body: wine }),
  remove: (id: string) => api<void>(`/api/wines/${enc(id)}`, { method: 'DELETE' }),
  decrement: (id: string) =>
    api<InventoryChange>(`/api/wines/${enc(id)}/decrement`, { method: 'POST' }),
  increment: (id: string) =>
    api<InventoryChange>(`/api/wines/${enc(id)}/increment`, { method: 'POST' }),
  assignSlot: (
    wineId: string,
    locationId: string | null,
    row: number | null,
    column: number | null,
  ) =>
    api<Wine>(`/api/cellar/locations/${enc(locationId ?? 'unassigned')}/assign-slot`, {
      method: 'POST',
      body: { wine_id: wineId, location_id: locationId, slot_row: row, slot_column: column },
    }),
}

export const racksApi = {
  list: () => allPages<CellarLocation>('/api/cellar/locations'),
  save: (rack: CellarLocation) =>
    api<CellarLocation>('/api/cellar/locations', { method: 'POST', body: rack }),
  update: (rack: CellarLocation) =>
    api<CellarLocation>(`/api/cellar/locations/${enc(rack.id)}`, { method: 'PUT', body: rack }),
  remove: (id: string) => api<void>(`/api/cellar/locations/${enc(id)}`, { method: 'DELETE' }),
}

export const merchantsApi = {
  list: () => allPages<Supplier>('/api/suppliers'),
  save: (merchant: Supplier) => api<Supplier>('/api/suppliers', { method: 'POST', body: merchant }),
  update: (merchant: Supplier) =>
    api<Supplier>(`/api/suppliers/${enc(merchant.id)}`, { method: 'PUT', body: merchant }),
  remove: (id: string) => api<void>(`/api/suppliers/${enc(id)}`, { method: 'DELETE' }),
}

export const imagesApi = {
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api<{ filename: string; url: string }>('/api/images/upload', {
      method: 'POST',
      body: form,
    })
  },
  fetch: (filename: string) => apiBlob(`/api/images/${enc(filename)}`),
}

export const sharingApi = {
  collections: () => api<Collection[]>('/api/collections'),
  leave: (owner: string) => api<void>(`/api/collections/${enc(owner)}`, { method: 'DELETE' }),
  shares: () => api<Share[]>('/api/shares'),
  share: (username: string, permission: SharePermission) =>
    api<Share>(`/api/shares/${enc(username)}`, { method: 'PUT', body: { permission } }),
  revoke: (username: string) => api<void>(`/api/shares/${enc(username)}`, { method: 'DELETE' }),
  searchUsers: (q: string) => api<string[]>('/api/users/search', { query: { q } }),
}

export interface NewUser extends ProfileFields {
  username: string
  password: string
  is_admin: boolean
}

export interface AdminUserFields extends ProfileFields {
  is_admin: boolean
  is_active: boolean
}

export const adminApi = {
  users: () => api<AdminUser[]>('/api/admin/users'),
  create: (user: NewUser) => api<AdminUser>('/api/admin/users', { method: 'POST', body: user }),
  update: (username: string, fields: AdminUserFields) =>
    api<AdminUser>(`/api/admin/users/${enc(username)}`, { method: 'PUT', body: fields }),
  resetPassword: (username: string, new_password: string) =>
    api<void>(`/api/admin/users/${enc(username)}/password`, {
      method: 'PUT',
      body: { new_password },
    }),
  remove: (username: string) =>
    api<void>(`/api/admin/users/${enc(username)}`, { method: 'DELETE' }),
}
