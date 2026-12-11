import type { AuthResponse, Character, CreateResponse, PartsConfig, Presets } from './types';

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '/api/v1';

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public retryAfter?: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit & { token?: string } = {}): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (init.token) headers.Authorization = `Bearer ${init.token}`;
  let res: Response;
  try {
    res = await fetch(BASE + path, { ...init, headers });
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', '通信に失敗しました。電波状況を確認して再試行してください。');
  }
  if (res.status === 204) return undefined as T;
  let body: any = null;
  try {
    body = await res.json();
  } catch {
    /* empty */
  }
  if (!res.ok) {
    const e = body?.error;
    throw new ApiError(res.status, e?.code ?? 'HTTP_ERROR', e?.message ?? `エラーが発生しました (${res.status})`, e?.retry_after);
  }
  return body as T;
}

export const api = {
  presets: () => request<Presets>('/presets'),
  create: (name: string, parts_config: PartsConfig, turnstile_token: string | null) =>
    request<CreateResponse>('/characters', { method: 'POST', body: JSON.stringify({ name, parts_config, turnstile_token }) }),
  auth: (character_id: string, access_code: string) =>
    request<AuthResponse>('/characters/auth', { method: 'POST', body: JSON.stringify({ character_id, access_code }) }),
  get: (id: string, token: string) => request<Character>(`/characters/${encodeURIComponent(id)}`, { token }),
  update: (id: string, token: string, name: string, parts_config: PartsConfig) =>
    request<Character>(`/characters/${encodeURIComponent(id)}`, { method: 'PUT', token, body: JSON.stringify({ name, parts_config }) }),
  remove: (id: string, token: string) => request<void>(`/characters/${encodeURIComponent(id)}`, { method: 'DELETE', token }),
};

/** spec 3.2-1: trim + uppercase */
export const normalizeInput = (s: string) => s.trim().toUpperCase();

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 429 && e.retryAfter) return `${e.message}`;
    return e.message;
  }
  return '予期しないエラーが発生しました。';
}

// sessionStorage helpers (spec 7.1: token kept in sessionStorage only)
export const session = {
  save(key: 'edit' | 'ar', v: { character_id: string; token: string; saved_at?: number }) {
    sessionStorage.setItem(`avatar.${key}`, JSON.stringify({ ...v, saved_at: Date.now() }));
  },
  load(key: 'edit' | 'ar'): { character_id: string; token: string } | null {
    try {
      return JSON.parse(sessionStorage.getItem(`avatar.${key}`) ?? 'null');
    } catch {
      return null;
    }
  },
  clear(key: 'edit' | 'ar') {
    sessionStorage.removeItem(`avatar.${key}`);
  },
};
