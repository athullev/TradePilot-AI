import { DEFAULT_API_CONFIG, type ApiConfig } from './config';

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
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  body?: unknown;
  authToken?: string;
  config?: Partial<ApiConfig>;
}

/**
 * Minimal typed fetch wrapper prepared for the future FastAPI backend.
 * Includes abort timeout handling and normalized error reporting.
 */
export async function apiFetch<T>(endpoint: string, options: RequestOptions = {}): Promise<T> {
  const cfg: ApiConfig = { ...DEFAULT_API_CONFIG, ...options.config };
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), cfg.timeoutMs);

  const headers: Record<string, string> = {
    Accept: 'application/json',
  };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (options.authToken) {
    headers['Authorization'] = `Bearer ${options.authToken}`;
  }

  try {
    const url = `${cfg.baseUrl.replace(/\/$/, '')}${endpoint}`;
    const response = await fetch(url, {
      method: options.method ?? 'GET',
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
    });

    if (!response.ok) {
      throw new ApiError(
        `FastAPI request failed with status ${response.status}`,
        response.status,
        endpoint,
      );
    }

    return (await response.json()) as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError(`Request timed out after ${cfg.timeoutMs}ms`, 408, endpoint);
    }
    throw new ApiError(
      err instanceof Error ? err.message : 'Unable to reach FastAPI endpoint',
      0,
      endpoint,
    );
  } finally {
    clearTimeout(timeout);
  }
}
