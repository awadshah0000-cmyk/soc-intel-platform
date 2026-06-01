// ── Incident types ───────────────────────────────────────────────────

export type IncidentStatus = "open" | "under_investigation" | "escalated" | "closed";
export type Severity = "low" | "medium" | "high" | "critical";
export type TriageLevel = "low" | "medium" | "high" | "critical";

export interface IncidentQueueItem {
  id: string;
  title: string;
  description: string | null;
  status: IncidentStatus;
  severity: Severity;
  confidence_score: number;
  alert_count: number;
  entity_count: number;
  top_severity: string | null;
  last_decision: Record<string, unknown> | null;
  latest_alert_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface IncidentQueueResponse {
  items: IncidentQueueItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface IncidentSummary {
  id: string;
  summary_type: string;
  content: string;
  created_at: string | null;
}

export interface IncidentDecision {
  id: string;
  action: string;
  analyst_id: string;
  reason: string;
  created_at: string | null;
}

export interface DecisionResponse {
  id: string;
  alert_id: string | null;
  incident_id: string | null;
  action: string;
  analyst_id: string;
  reason: string | null;
  created_at: string | null;
}

export interface IncidentEntity {
  id: string;
  value: string;
  entity_type: string;
  first_seen: string | null;
  last_seen: string | null;
  alert_ids: string[];
}

export interface AlertSummary {
  id: string;
  source: string;
  severity: Severity;
  title: string | null;
  fingerprint: string | null;
  status: string;
  confidence_score: number | null;
  created_at: string | null;
}

export interface AssigneeInfo {
  id: string;
  email: string;
  display_name: string | null;
  role: string;
}

export interface IncidentDetail {
  id: string;
  title: string;
  description: string | null;
  status: IncidentStatus;
  severity: Severity;
  confidence_score: number | null;
  alert_count: number;
  tags: Record<string, unknown> | null;
  alerts: AlertSummary[];
  entities: IncidentEntity[];
  summaries: IncidentSummary[];
  decisions: IncidentDecision[];
  assigned_to: AssigneeInfo | null;
  assigned_at: string | null;
  triage_score: number | null;
  triage_level: TriageLevel | null;
  created_at: string;
  updated_at: string;
}

// ── Auth types ───────────────────────────────────────────────────────

export interface LoginRequest {
  email: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface CurrentUser {
  id: string;
  email: string;
  display_name: string;
  role: string;
  permissions: string[];
}

// ── WebSocket types ──────────────────────────────────────────────────

export type WsEventType =
  | "alert.created"
  | "alert.updated"
  | "incident.updated"
  | "decision.recorded";

export type WsEventTypeExtended =
  | WsEventType
  | "comment.created"
  | "comment.updated"
  | "comment.deleted"
  | "attachment.uploaded"
  | "attachment.deleted"
  | "incident.status_changed"
  | "incident.assigned"
  | "incident.reassigned"
  | "incident.claimed"
  | "activity.created"
  | "notification.created"
  | "notification.read"
  | "notification.read-all";

export interface WsAlertEvent {
  event: WsEventTypeExtended;
  payload: Record<string, unknown>;
  timestamp: string;
}

// ── Notification types ──────────────────────────────────────────────

export interface NotificationItem {
  id: string;
  user_id: string;
  type: string;
  title: string;
  message: string;
  related_incident_id: string | null;
  related_comment_id: string | null;
  is_read: boolean;
  created_at: string | null;
  read_at: string | null;
}

export interface NotificationListResponse {
  items: NotificationItem[];
  total: number;
  unread_count: number;
  limit: number;
  offset: number;
}

export type WsNotificationEvent =
  | { event: "notification.created"; notification: NotificationItem; user_id: string }
  | { event: "notification.read"; notification_id: string; user_id: string }
  | { event: "notification.read-all"; user_id: string };

// ── Dashboard UI types ───────────────────────────────────────────────

export interface TelemetryMetric {
  label: string;
  value: string | number;
  change: number;
  trend: "up" | "down" | "neutral";
  icon?: string;
  severity?: Severity;
}

// ── Activity Feed types ────────────────────────────────────────────

export interface ActivityItem {
  id: string;
  incident_id: string;
  source_type: "timeline_event" | "comment" | "attachment";
  source_id: string;
  event_type: string;
  title: string;
  description: string | null;
  actor_id: string | null;
  actor_display_name: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface ActivityCursorResponse {
  items: ActivityItem[];
  cursor: string | null;
  total: number;
  limit: number;
  source_types: string[] | null;
}

// ── Timeline types ──────────────────────────────────────────────────

export interface TimelineEvent {
  id: string;
  incident_id: string;
  actor_id: string | null;
  actor_display_name: string | null;
  event_type: string;
  title: string;
  description: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface TimelineListResponse {
  items: TimelineEvent[];
  total: number;
  limit: number;
  offset: number;
  event_types: string[] | null;
}

// ── User list types ────────────────────────────────────────────────

export interface UserListItem {
  id: string;
  email: string;
  display_name: string | null;
  role: string;
}

// ── Entity types ────────────────────────────────────────────────────

export interface EntityResponse {
  id: string;
  value: string;
  entity_type: string;
  first_seen: string | null;
  last_seen: string | null;
  tags: Record<string, unknown> | null;
}

export interface EntitySearchResult {
  items: EntityResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface EntityAlertRef {
  id: string;
  source: string;
  severity: Severity;
  title: string | null;
  fingerprint: string | null;
  status: string;
  confidence_score: number | null;
  incident_id: string | null;
  created_at: string | null;
}

export interface EntityIncidentRef {
  id: string;
  title: string;
  status: IncidentStatus;
  severity: Severity;
  created_at: string | null;
}

export interface EntityProfile {
  id: string;
  value: string;
  entity_type: string;
  first_seen: string | null;
  last_seen: string | null;
  tags: Record<string, unknown> | null;
  alerts: EntityAlertRef[];
  incidents: EntityIncidentRef[];
  alert_count: number;
  incident_count: number;
}
