import type {
  AskResponse,
  ChatMessageRecord,
  LeaderboardEntry,
  MatchDetail,
  PredictionBucket,
  PredictionRecord,
  PublicUser,
} from '../types';

const TOKEN_KEY = 'krikbuzz_token';
const USER_KEY = 'krikbuzz_user';
const API_BASE = ((import.meta.env.VITE_API_URL as string | undefined) ?? '').replace(/\/+$/, '');

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getStoredUser(): PublicUser | null {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as PublicUser) : null;
  } catch {
    return null;
  }
}

export function saveAuth(token: string, user: PublicUser): void {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearAuth(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (!headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  const text = await resp.text();
  let json: Record<string, unknown> | null = null;
  try {
    json = text ? (JSON.parse(text) as Record<string, unknown>) : null;
  } catch {
    json = null;
  }
  if (!resp.ok) {
    const detail = json?.detail ?? json?.error ?? text;
    let message = `Request failed (${resp.status})`;
    if (typeof detail === 'string') message = detail;
    else if (detail && typeof detail === 'object') {
      const obj = detail as Record<string, unknown>;
      message = String(obj.reason || obj.error || message);
    }
    throw new ApiError(resp.status, message, detail);
  }
  return (json ?? {}) as T;
}

export const api = {
  signup: (email: string, password: string, name: string) =>
    apiFetch<{ token: string; user: PublicUser }>('/api/auth/signup', {
      method: 'POST',
      body: JSON.stringify({ email, password, name }),
    }),
  login: (email: string, password: string) =>
    apiFetch<{ token: string; user: PublicUser }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  me: () => apiFetch<{ user: PublicUser }>('/api/auth/me'),
  getMatchDetail: (matchId: string) => apiFetch<MatchDetail>(`/api/matches/${matchId}`),
  getLeaderboard: (matchId: string) =>
    apiFetch<{
      matchId: string;
      leaderboard: LeaderboardEntry[];
      me: LeaderboardEntry | null;
      myPredictions: PredictionRecord[];
    }>(`/api/matches/${matchId}/leaderboard`),
  submitPrediction: (matchId: string, innings: number, over: number, bucket: PredictionBucket) =>
    apiFetch<{ prediction: PredictionRecord }>(`/api/matches/${matchId}/predictions`, {
      method: 'POST',
      body: JSON.stringify({ innings, over, bucket }),
    }),
  getChat: (matchId: string) =>
    apiFetch<{ messages: ChatMessageRecord[] }>(`/api/matches/${matchId}/chat?limit=60`),
  postChat: (matchId: string, text: string) =>
    apiFetch<{ message: ChatMessageRecord }>(`/api/matches/${matchId}/chat`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    }),
  askMatch: (matchId: string, question: string) =>
    apiFetch<AskResponse>(`/api/matches/${matchId}/ask`, {
      method: 'POST',
      body: JSON.stringify({ question }),
    }),
  simulate: (
    matchId: string,
    payload: {
      action: 'ball' | 'pause' | 'resume' | 'reset';
      count?: number;
      ball?: {
        runsBatter: number;
        extrasRuns: number;
        extraType: 'wide' | 'no_ball' | 'bye' | 'leg_bye' | null;
        isWicket: boolean;
        wicketType: string | null;
      };
    }
  ) =>
    apiFetch<Record<string, unknown>>(`/api/matches/${matchId}/simulate`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getVapidKey: () =>
    apiFetch<{ enabled: boolean; publicKey: string | null }>('/api/push/vapid-public-key'),
  subscribePush: (matchId: string, sub: PushSubscriptionJSON) =>
    apiFetch<{ subscribed: boolean }>('/api/push/subscribe', {
      method: 'POST',
      body: JSON.stringify({
        matchId,
        endpoint: sub.endpoint,
        keys: sub.keys,
      }),
    }),
};
