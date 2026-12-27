// Every request the page makes to the service goes through `request`.
//
// The service logs the browser in itself and holds the session, so the browser
// carries one HttpOnly cookie and this code never sees a token. The page and
// /api share one origin: Caddy, or Vite's proxy in development, passes /api to
// the service, and production's route sends it there directly.

const LOGIN = '/api/auth/login'
const LOGOUT = '/api/auth/logout'

// The service refuses its session cookie on a request without this header,
// which a page on another origin cannot add without a preflight the service
// never answers.
const CSRF_HEADER = 'X-CSRF'

// A login that completes while the service still answers 401, as with cookies
// blocked, would send the browser round the provider forever. A refused
// callback's link starts a second login inside the window, so a third start is
// the loop, and its read fails instead.
const LOGIN_WINDOW_MS = 60_000
const LOGIN_STARTS_ALLOWED = 2
const LOGIN_STARTS_KEY = 'doit.loginStarts'

const ENDED_ON_WRITE = 'Your login has ended, so this change was not saved. Copy your edit, then reload the page to log in again.'
const ENDED_WITH_UNSAVED = 'Your login has ended. Copy your edit, then reload the page to log in again.'
const LOGIN_LOOPED = 'Logging in did not complete. Wait a minute, then reload the page.'
const UNREACHABLE = 'The service could not be reached. Check the connection, then try again.'

export interface RequestOptions {
  method?: 'GET' | 'PUT' | 'POST' | 'DELETE'
  body?: unknown
  // A read made while the page holds something the person typed and has not
  // saved. A 401 fails it in place, as it does a write, because sending the
  // browser to log in would drop the edit.
  holdsUnsaved?: boolean
}

// The service's answer to a request it refused: its status and its one sentence.
export class Refused extends Error {
  readonly status: number
  readonly code?: string

  constructor(status: number, message: string, code?: string) {
    super(message)
    this.name = 'Refused'
    this.status = status
    this.code = code
  }
}

// One start per page: the reads a page fires together all get the 401.
let loggingIn = false

function recentLoginStarts(now: number): number[] {
  try {
    const starts = JSON.parse(sessionStorage.getItem(LOGIN_STARTS_KEY) ?? '[]') as number[]
    return starts.filter((at) => now - at < LOGIN_WINDOW_MS)
  } catch {
    return []
  }
}

function sendToLogin(): boolean {
  if (loggingIn) return true
  const now = Date.now()
  const recent = recentLoginStarts(now)
  if (recent.length >= LOGIN_STARTS_ALLOWED) return false
  sessionStorage.setItem(LOGIN_STARTS_KEY, JSON.stringify([...recent, now]))
  loggingIn = true
  location.assign(loginHref(location.pathname + location.search + location.hash))
  return true
}

export function loginHref(returnTo: string): string {
  return `${LOGIN}?return_to=${encodeURIComponent(returnTo)}`
}

async function refusalOf(response: Response): Promise<Refused> {
  try {
    const body = (await response.json()) as { message?: unknown; code?: unknown }
    if (typeof body.message === 'string' && body.message) {
      return new Refused(response.status, body.message, typeof body.code === 'string' ? body.code : undefined)
    }
  } catch {
    // A proxy's own error page carries no JSON, so the status text speaks for it.
  }
  return new Refused(response.status, `${response.status} ${response.statusText}`.trim())
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? 'GET'
  const headers: Record<string, string> = { [CSRF_HEADER]: '1', Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  let response: Response
  try {
    response = await fetch(path, {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      credentials: 'same-origin',
    })
  } catch {
    throw new Refused(0, UNREACHABLE)
  }
  if (response.status === 401) {
    if (method !== 'GET') throw new Refused(401, ENDED_ON_WRITE)
    if (options.holdsUnsaved) throw new Refused(401, ENDED_WITH_UNSAVED)
    // The page is leaving, so the caller never settles and shows no error.
    if (sendToLogin()) return new Promise<T>(() => {})
    throw new Refused(401, LOGIN_LOOPED)
  }
  if (!response.ok) throw await refusalOf(response)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

// Ends this browser's session at the service. The identity provider keeps its
// own, so a login after it may complete without asking anything.
export async function logOut(): Promise<void> {
  await request<void>(LOGOUT, { method: 'POST' })
}
