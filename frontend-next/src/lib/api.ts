"use client";

import type {
  CurrentUser,
  IncidentDetail,
  IncidentQueueResponse,
  TokenResponse,
} from "@/types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

let authToken: string | null = null;

export function setAuthToken(token: string | null) {
  authToken = token;
  if (token) {
    localStorage.setItem("soc_auth_token", token);
  } else {
    localStorage.removeItem("soc_auth_token");
  }
}

export function getAuthToken(): string | null {
  if (!authToken) {
    authToken = localStorage.getItem("soc_auth_token");
  }
  return authToken;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = getAuthToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }

  return res.json() as Promise<T>;
}

// ── Auth ─────────────────────────────────────────────────────────────

export async function login(email: string, password: string): Promise<TokenResponse> {
  const res = await request<TokenResponse>("/api/routes/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  setAuthToken(res.access_token);
  return res;
}

export async function getCurrentUser(): Promise<CurrentUser> {
  return request<CurrentUser>("/api/routes/auth/me");
}

export async function register(email: string, password: string, displayName?: string) {
  return request("/api/routes/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password, display_name: displayName }),
  });
}

// ── Incidents ────────────────────────────────────────────────────────

export interface IncidentsQuery {
  status?: string;
  severity?: string;
  search?: string;
  sort_by?: string;
  sort_dir?: string;
  limit?: number;
  offset?: number;
}

export async function getIncidents(
  query: IncidentsQuery = {},
): Promise<IncidentQueueResponse> {
  const params = new URLSearchParams();
  Object.entries(query).forEach(([k, v]) => {
    if (v !== undefined && v !== null) {
      params.set(k, String(v));
    }
  });
  const qs = params.toString();
  return request<IncidentQueueResponse>(
    `/api/routes/incidents${qs ? `?${qs}` : ""}`,
  );
}

export async function getInvestigation(
  incidentId: string,
): Promise<IncidentDetail> {
  return request<IncidentDetail>(
    `/api/routes/investigation/${incidentId}`,
  );
}

// ── WebSocket URL builder ────────────────────────────────────────────

export function getWebSocketUrl(): string {
  const token = getAuthToken();
  const wsBase = API_BASE.replace(/^http/, "ws");
  return `${wsBase}/ws/alerts?token=${token}`;
}
