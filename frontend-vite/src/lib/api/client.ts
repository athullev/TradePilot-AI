import { getRuntimeApiConfig, type ApiConfig } from './config';

export class ApiError extends Error {
  status: number;
  endpoint: string;

  constructor(message: string, status: number, endpoint: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.endpoint = endpoint;
  }
}

export interface RequestOptions {
  config?: Partial<ApiConfig>;
  signal?: AbortSignal;
  fetchImpl?: typeof fetch;
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
  body?: unknown;
}

const API_KEY_STORAGE = 'tradepilot.apiKey';

/** Optional backend API key, kept in this browser session only (never bundled). */
export function getSessionApiKey(): string | null {
  try {
    return globalThis.sessionStorage?.getItem(API_KEY_STORAGE) || null;
  } catch {
    return null;
  }
}

export function setSessionApiKey(value: string | null): void {
  try {
    if (value) globalThis.sessionStorage?.setItem(API_KEY_STORAGE, value);
    else globalThis.sessionStorage?.removeItem(API_KEY_STORAGE);
  } catch {
    /* storage unavailable */
  }
}

function detailMessage(body: unknown): string | null {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { msg?: unknown };
      if (typeof first?.msg === 'string') return first.msg;
    }
  }
  return null;
}

/**
 * Typed request against the FastAPI backend, with a timeout and normalised
 * errors. Reads use GET. Writes (watchlist, kill switch, settings) send
 * the session API key when one has been entered in Settings.
 */
export async function apiFetch<T>(endpoint: string, options: RequestOptions = {}): Promise<T> {
  const cfg: ApiConfig = { ...getRuntimeApiConfig(), ...options.config };
  const doFetch = options.fetchImpl ?? fetch;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), cfg.timeoutMs);
  const onOuterAbort = () => controller.abort();
  options.signal?.addEventListener('abort', onOuterAbort);

  try {
    const url = `${cfg.baseUrl.replace(/\/$/, '')}${endpoint}`;
    const method = options.method ?? 'GET';
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (options.body !== undefined) headers['Content-Type'] = 'application/json';
    const apiKey = method === 'GET' ? null : getSessionApiKey();
    if (apiKey) headers['X-API-Key'] = apiKey;
    const response = await doFetch(url, {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: controller.signal,
    });

    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }

    if (!response.ok) {
      throw new ApiError(
        detailMessage(body) ?? `Backend request failed with status ${response.status}`,
        response.status,
        endpoint,
      );
    }

    if (body === null) {
      throw new ApiError('Backend returned an empty or invalid response.', response.status, endpoint);
    }

    return body as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof Error && err.name === 'AbortError') {
      throw new ApiError(
        options.signal?.aborted ? 'Request cancelled.' : `Request timed out after ${cfg.timeoutMs} ms.`,
        408,
        endpoint,
      );
    }
    throw new ApiError(
      `Cannot reach the TradePilot backend at ${cfg.baseUrl}. Is it running?`,
      0,
      endpoint,
    );
  } finally {
    clearTimeout(timeout);
    options.signal?.removeEventListener('abort', onOuterAbort);
  }
}
