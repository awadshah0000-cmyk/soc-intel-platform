"use client";

import type {
  ActivityCursorResponse,
  AttachmentListResponse,
  AttachmentResponse,
  CommentListResponse,
  CommentResponse,
  CurrentUser,
  DecisionResponse,
  IncidentDetail,
  IncidentQueueResponse,
  NotificationListResponse,
  NotificationItem,
  TimelineListResponse,
  TokenResponse,
  UserListItem,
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

export async function updateProfile(data: { display_name?: string }): Promise<CurrentUser> {
  return request<CurrentUser>("/api/routes/auth/me", {
    method: "PATCH",
    body: JSON.stringify(data),
  });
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

// ── Entities ─────────────────────────────────────────────────────────

export interface EntityQuery {
  q?: string;
  entity_type?: string;
  limit?: number;
  offset?: number;
}

export interface EntityProfile {
  id: string;
  value: string;
  entity_type: string;
  first_seen: string | null;
  last_seen: string | null;
  tags: Record<string, unknown> | null;
  alerts: Array<{
    id: string;
    source: string;
    severity: string;
    title: string | null;
    fingerprint: string | null;
    status: string;
    confidence_score: number | null;
    incident_id: string | null;
    created_at: string | null;
  }>;
  incidents: Array<{
    id: string;
    title: string;
    status: string;
    severity: string;
    created_at: string | null;
  }>;
  alert_count: number;
  incident_count: number;
}

export interface EntitySearchResult {
  items: Array<{
    id: string;
    value: string;
    entity_type: string;
    first_seen: string | null;
    last_seen: string | null;
    tags: Record<string, unknown> | null;
  }>;
  total: number;
  limit: number;
  offset: number;
}

export async function searchEntities(
  query: EntityQuery = {},
): Promise<EntitySearchResult> {
  const params = new URLSearchParams();
  Object.entries(query).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') {
      params.set(k, String(v));
    }
  });
  const qs = params.toString();
  return request<EntitySearchResult>(
    `/api/routes/entities${qs ? `?${qs}` : ""}`,
  );
}

export async function getEntityProfile(
  entityId: string,
): Promise<EntityProfile> {
  return request<EntityProfile>(`/api/routes/entities/${entityId}`);
}

// ── Timeline ─────────────────────────────────────────────────────────

export interface TimelineQuery {
  event_types?: string;
  limit?: number;
  offset?: number;
}

export async function getTimeline(
  incidentId: string,
  query: TimelineQuery = {},
): Promise<TimelineListResponse> {
  const params = new URLSearchParams();
  Object.entries(query).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') {
      params.set(k, String(v));
    }
  });
  const qs = params.toString();
  return request<TimelineListResponse>(
    `/api/routes/incidents/${incidentId}/timeline${qs ? `?${qs}` : ""}`,
  );
}

// ── Actions (Decisions) ─────────────────────────────────────────────

export async function recordAction(
  incidentId: string,
  action: string,
  analystId: string,
  reason?: string,
): Promise<DecisionResponse> {
  return request<DecisionResponse>(
    `/api/routes/investigation/${incidentId}/action`,
    {
      method: "POST",
      body: JSON.stringify({ action, analyst_id: analystId, reason }),
    },
  );
}

// ── Notifications ────────────────────────────────────────────────────

export interface NotificationsQuery {
  limit?: number;
  offset?: number;
  unread_only?: boolean;
}

export async function getNotifications(
  query: NotificationsQuery = {},
): Promise<NotificationListResponse> {
  const params = new URLSearchParams();
  Object.entries(query).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') {
      params.set(k, String(v));
    }
  });
  const qs = params.toString();
  return request<NotificationListResponse>(
    `/api/routes/notifications${qs ? `?${qs}` : ""}`,
  );
}

export async function getUnreadCount(): Promise<{ count: number }> {
  return request<{ count: number }>("/api/routes/notifications/unread-count");
}

export async function markNotificationRead(
  notificationId: string,
): Promise<NotificationItem> {
  return request<NotificationItem>(
    `/api/routes/notifications/${notificationId}/read`,
    { method: "PATCH" },
  );
}

export async function markAllNotificationsRead(): Promise<{ updated: number }> {
  return request<{ updated: number }>(
    "/api/routes/notifications/read-all",
    { method: "PATCH" },
  );
}

// ── Activity Feed ────────────────────────────────────────────────────

export interface ActivityQuery {
  source_types?: string;
  cursor?: string;
  limit?: number;
}

export async function getActivity(
  incidentId: string,
  query: ActivityQuery = {},
): Promise<ActivityCursorResponse> {
  const params = new URLSearchParams();
  Object.entries(query).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') {
      params.set(k, String(v));
    }
  });
  const qs = params.toString();
  return request<ActivityCursorResponse>(
    `/api/routes/incidents/${incidentId}/activity${qs ? `?${qs}` : ""}`,
  );
}

// ── Users / Analysts ──────────────────────────────────────────────────

export async function listUsers(): Promise<UserListItem[]> {
  return request<UserListItem[]>("/api/routes/auth/users");
}

export async function claimIncident(incidentId: string): Promise<{ id: string; assigned_to: string; assigned_at: string; message: string }> {
  return request(`/api/routes/incidents/${incidentId}/claim`, { method: "POST" });
}

export async function assignIncident(incidentId: string, assigneeId: string): Promise<{ id: string; assigned_to: string; message: string }> {
  return request(`/api/routes/incidents/${incidentId}/assign`, {
    method: "POST",
    body: JSON.stringify({ assignee_id: assigneeId }),
  });
}

export async function updateIncidentStatus(incidentId: string, status: string): Promise<{ id: string; old_status: string; new_status: string; message: string }> {
  return request(`/api/routes/incidents/${incidentId}/status`, {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });
}

// ── Comments ───────────────────────────────────────────────────────────

export async function createComment(incidentId: string, content: string, parentCommentId?: string): Promise<CommentResponse> {
  return request(`/api/routes/incidents/${incidentId}/comments`, {
    method: "POST",
    body: JSON.stringify({ content, parent_comment_id: parentCommentId || null }),
  });
}

export async function getComments(incidentId: string, limit = 50, offset = 0): Promise<CommentListResponse> {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  return request(`/api/routes/incidents/${incidentId}/comments?${params}`);
}

export async function deleteComment(commentId: string): Promise<void> {
  await request(`/api/routes/comments/${commentId}`, { method: "DELETE" });
}

// ── Attachments ────────────────────────────────────────────────────────

export async function uploadAttachment(incidentId: string, file: File): Promise<AttachmentResponse> {
  const token = getAuthToken();
  const formData = new FormData();
  formData.append("file", file);

  const res = await fetch(`${API_BASE}/api/routes/incidents/${incidentId}/attachments`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: formData,
  });

  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }

  return res.json() as Promise<AttachmentResponse>;
}

export async function getAttachments(incidentId: string, limit = 50, offset = 0): Promise<AttachmentListResponse> {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  return request(`/api/routes/incidents/${incidentId}/attachments?${params}`);
}

export async function deleteAttachment(attachmentId: string): Promise<void> {
  await request(`/api/routes/attachments/${attachmentId}`, { method: "DELETE" });
}

export function getAttachmentDownloadUrl(attachmentId: string): string {
  const token = getAuthToken();
  return `${API_BASE}/api/routes/attachments/${attachmentId}/download?token=${token}`;
}

// ── WebSocket URL builder ────────────────────────────────────────────

export function getWebSocketUrl(): string {
  const token = getAuthToken();
  const wsBase = API_BASE.replace(/^http/, "ws");
  return `${wsBase}/ws/alerts?token=${token}`;
}
