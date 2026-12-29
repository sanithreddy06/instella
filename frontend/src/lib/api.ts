/** Minimal typed HTTP client for the Instella API. Tokens live in sessionStorage (cleared when the tab closes). */
export const demoMode = window.location.hostname === 'instella.cv'
  && /^\/demo(?:\/|$)/.test(window.location.pathname);
export const sessionPrefix = demoMode ? 'demo.' : '';
const origin = demoMode ? 'https://instella-reva-demo.onrender.com' : (import.meta.env.VITE_API_ORIGIN || '').trim().replace(/\/+$/, '');
if (origin && (!origin.startsWith('https://') || new URL(origin).origin !== origin)) {
  throw new Error('VITE_API_ORIGIN must be an HTTPS origin without a path.');
}
const BASE = `${origin}/api/v1`;

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

const store = {
  get access() { try { return sessionStorage.getItem(sessionPrefix + 'acedra.access'); } catch { return null; } },
  get refresh() { try { return sessionStorage.getItem(sessionPrefix + 'acedra.refresh'); } catch { return null; } },
  set(access: string, refresh: string) { try { sessionStorage.setItem(sessionPrefix + 'acedra.access', access); sessionStorage.setItem(sessionPrefix + 'acedra.refresh', refresh); } catch { /* ignore */ } },
  clear() { try { sessionStorage.removeItem(sessionPrefix + 'acedra.access'); sessionStorage.removeItem(sessionPrefix + 'acedra.refresh'); for (const key of Object.keys(sessionStorage)) { if (key.startsWith(sessionPrefix + 'kp.assistant.') || key.startsWith(sessionPrefix + 'kp.saathi.')) sessionStorage.removeItem(key); } } catch { /* ignore */ } },
};
export const tokens = store;

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) { onUnauthorized = fn; }

export type Params = Record<string, string | number | boolean | undefined | null>;

function qs(params?: Params) {
  if (!params) return '';
  const p = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '');
  return p.length ? '?' + new URLSearchParams(p.map(([k, v]) => [k, String(v)])).toString() : '';
}

let refreshing: Promise<boolean> | null = null;
async function tryRefresh(): Promise<boolean> {
  const rt = store.refresh;
  if (!rt) return false;
  refreshing ??= fetch(`${BASE}/auth/refresh`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ refresh_token: rt }),
  }).then(async (r) => {
    if (!r.ok) return false;
    const d: { access_token: string; refresh_token: string } = await r.json();
    store.set(d.access_token, d.refresh_token);
    return true;
  }).catch(() => false).finally(() => { setTimeout(() => { refreshing = null; }, 0); });
  return refreshing;
}

async function request<T>(method: string, path: string, body?: unknown, params?: Params, retry = true): Promise<T> {
  const headers: Record<string, string> = {};
  const isForm = body instanceof FormData;
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json';
  if (store.access) headers.Authorization = `Bearer ${store.access}`;
  const res = await fetch(`${BASE}${path}${qs(params)}`, {
    method, headers, body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  });
  if (res.status === 401 && retry && store.refresh && !path.startsWith('/auth/')) {
    if (await tryRefresh()) return request<T>(method, path, body, params, false);
  }
  if (res.status === 401 && !path.startsWith('/auth/login') && !path.startsWith('/auth/invitations')) {
    store.clear();
    onUnauthorized();
  }
  const ct = res.headers.get('content-type') || '';
  const data: unknown = ct.includes('application/json') ? await res.json() : await res.text();
  if (!res.ok) throw new ApiError(errorDetail(data), res.status);
  return data as T;
}

/** The server's error message (`detail`, else `message`), or a generic fallback. */
function errorDetail(data: unknown): string {
  if (typeof data === 'string' && data) return data;
  if (data && typeof data === 'object') {
    const { detail, message } = data as { detail?: unknown; message?: unknown };
    if (typeof detail === 'string') return detail;
    if (typeof message === 'string') return message;
  }
  return 'Something went wrong. Try again.';
}

/** A readable message for anything caught from an API call or other async work. */
export function errorMessage(e: unknown, fallback = 'Something went wrong. Try again.'): string {
  return e instanceof Error && e.message ? e.message : fallback;
}

/** Typed HTTP verbs. Pass the expected response type, e.g. `api.post<Recommendation>(...)`. */
export const api = {
  get: <T = unknown>(path: string, params?: Params) => request<T>('GET', path, undefined, params),
  post: <T = unknown>(path: string, body?: unknown, params?: Params) => request<T>('POST', path, body ?? {}, params),
  put: <T = unknown>(path: string, body?: unknown) => request<T>('PUT', path, body ?? {}),
  patch: <T = unknown>(path: string, body?: unknown) => request<T>('PATCH', path, body ?? {}),
  del: <T = unknown>(path: string) => request<T>('DELETE', path),
  async download(path: string, filename: string) {
    const res = await fetch(`${BASE}${path}`, { headers: store.access ? { Authorization: `Bearer ${store.access}` } : {} });
    if (!res.ok) throw new ApiError('Download failed', res.status);
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement('a');
    a.href = url; a.download = filename; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};
