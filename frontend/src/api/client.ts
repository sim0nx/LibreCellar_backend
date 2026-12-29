/** Minimal typed wrapper around fetch for the LibreCellar API (same origin). */

import { ref } from 'vue'

const TOKEN_KEY = 'librecellar.token'

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message)
  }
}

/** False after a request that did not get through to the server, until one does again. */
export const serverReachable = ref(true)

let onUnauthorized: (() => void) | null = null

/** Called when the server rejects the stored login (expired, revoked, user deactivated). */
export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    // Storage unavailable (private mode): the login lasts for this page only
  }
}

function errorMessage(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    // FastAPI validation errors
    return detail
      .map(
        (d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join('.')}: ${d.msg}`,
      )
      .join('; ')
  }
  return `Request failed (HTTP ${status})`
}

export interface RequestOptions {
  method?: string
  body?: unknown
  query?: Record<string, string | number | undefined | null>
}

async function send(
  path: string,
  { method = 'GET', body, query }: RequestOptions = {},
): Promise<Response> {
  const url = new URL(path, window.location.origin)
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null) url.searchParams.set(key, String(value))
  }
  // Tells the backend not to answer 401 with a Basic challenge (which opens a browser dialog)
  const headers: Record<string, string> = { 'X-Requested-With': 'XMLHttpRequest' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let payload: BodyInit | undefined
  if (body instanceof FormData) {
    payload = body
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }

  let resp: Response
  try {
    resp = await fetch(url, { method, headers, body: payload })
  } catch {
    serverReachable.value = false
    throw new ApiError(0, 'The server is not reachable')
  }
  // 502-504: the reverse proxy answers, but the LibreCellar server behind it does not
  serverReachable.value = ![502, 503, 504].includes(resp.status)
  if (!resp.ok) {
    const data = await resp.json().catch(() => null)
    if (resp.status === 401 && token) onUnauthorized?.()
    throw new ApiError(resp.status, errorMessage(resp.status, data))
  }
  return resp
}

export async function api<T>(path: string, options?: RequestOptions): Promise<T> {
  const resp = await send(path, options)
  return (resp.status === 204 ? undefined : await resp.json()) as T
}

export async function apiBlob(path: string): Promise<Blob> {
  return (await send(path)).blob()
}
