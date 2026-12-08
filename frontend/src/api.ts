// The one place the frontend talks to the API. Everything goes through `/api`, which
// Vite (dev) or the reverse proxy (prod) forwards to FastAPI.

const TOKEN_KEY = 'gst.token'
export const UNAUTHORIZED_EVENT = 'gst:unauthorized'

export type Me = { id: string; firm_id: string; email: string; full_name: string; role: string }
export type Client = {
  id: string
  name: string
  gstin: string
  state_code: string
  phone: string | null
  created_at: string
}
export type StateRow = { code: string; name: string }

export class ApiError extends Error {
  readonly status: number
  readonly detail: unknown

  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : `HTTP ${status}`)
    this.status = status
    this.detail = detail
  }
}

// Kept in sessionStorage (not localStorage) so closing the tab logs the user out.
export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY)
}

export function clearToken(): void {
  sessionStorage.removeItem(TOKEN_KEY)
}

async function errorFrom(resp: Response): Promise<ApiError> {
  let detail: unknown = null
  try {
    detail = ((await resp.json()) as { detail?: unknown }).detail ?? null
  } catch {
    // non-JSON error body: keep detail null
  }
  return new ApiError(resp.status, detail)
}

export type ApiInit = Omit<RequestInit, 'body'> & { json?: unknown }

export async function apiFetch<T>(path: string, init: ApiInit = {}): Promise<T> {
  const { json, ...rest } = init
  const headers = new Headers(rest.headers)
  const token = getToken()
  if (token !== null) headers.set('Authorization', `Bearer ${token}`)
  let body: string | undefined
  if (json !== undefined) {
    headers.set('Content-Type', 'application/json')
    body = JSON.stringify(json)
  }
  const resp = await fetch(`/api${path}`, { ...rest, headers, body })
  if (resp.status === 401) {
    clearToken()
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
    throw await errorFrom(resp)
  }
  if (!resp.ok) throw await errorFrom(resp)
  return (resp.status === 204 ? undefined : await resp.json()) as T
}

/** Email + password -> token in sessionStorage. A wrong password throws ApiError(401). */
export async function login(email: string, password: string): Promise<void> {
  const body = new URLSearchParams({ username: email.trim(), password })
  const resp = await fetch('/api/auth/login', { method: 'POST', body })
  if (!resp.ok) throw await errorFrom(resp)
  const { access_token } = (await resp.json()) as { access_token: string }
  sessionStorage.setItem(TOKEN_KEY, access_token)
}
