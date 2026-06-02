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
  | "notification.read-all"
  | "sla.policy.created"
  | "sla.breach.created"
  | "escalation.rule.created"
  | "escalation.triggered"
  | "analyst.overloaded";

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

// ── Comment types ───────────────────────────────────────────────────

export interface CommentResponse {
  id: string;
  incident_id: string;
  author_id: string;
  author_display_name: string | null;
  content: string;
  parent_comment_id: string | null;
  is_deleted: boolean;
  reply_count: number;
  created_at: string;
  updated_at: string;
}

export interface CommentListResponse {
  items: CommentResponse[];
  total: number;
  limit: number;
  offset: number;
}

// ── Attachment types ─────────────────────────────────────────────────

export interface AttachmentResponse {
  id: string;
  incident_id: string;
  uploaded_by: string;
  uploader_display_name: string | null;
  filename: string;
  content_type: string;
  file_size: number;
  sha256_hash: string;
  is_deleted: boolean;
  created_at: string;
}

export interface AttachmentListResponse {
  items: AttachmentResponse[];
  total: number;
  limit: number;
  offset: number;
}

// ── User list types ────────────────────────────────────────────────

export interface UserListItem {
  id: string;
  email: string;
  display_name: string | null;
  role: string;
}

// ── SLA types ────────────────────────────────────────────────────────

export interface SLAPolicy {
  id: string;
  name: string;
  severity_level: Severity;
  response_time_minutes: number;
  resolution_time_minutes: number;
  is_active: boolean;
  created_at: string;
}

export interface SLAPolicyListResponse {
  items: SLAPolicy[];
  total: number;
}

export interface SLABreach {
  id: string;
  incident_id: string;
  sla_policy_id: string;
  breach_type: "response" | "resolution";
  breached_at: string;
  severity_snapshot: Severity;
}

// ── Escalation types ────────────────────────────────────────────────

export interface EscalationRule {
  id: string;
  name: string;
  description: string | null;
  severity_level: string;
  trigger_type: "sla_breach" | "time_based" | "status_based";
  trigger_threshold_minutes: number | null;
  escalation_level: number;
  target_role: "analyst" | "manager" | "admin";
  is_active: boolean;
  created_at: string;
}

export interface EscalationRuleListResponse {
  items: EscalationRule[];
  total: number;
}

export interface EscalationEvent {
  id: string;
  incident_id: string;
  rule_id: string | null;
  triggered_at: string;
  escalated_from_role: string | null;
  escalated_to_role: string;
  escalated_to_user_id: string | null;
  reason: string | null;
  escalation_level: number;
}

export interface EscalationEventListResponse {
  items: EscalationEvent[];
  total: number;
}

export interface IncidentEscalationStatus {
  incident_id: string;
  escalation_level: number;
  current_events: EscalationEvent[];
  escalated_to_role: string | null;
  escalated_to_user_id: string | null;
  escalated_at: string | null;
}

// ── Assignment types ────────────────────────────────────────────────

export interface AnalystWorkloadItem {
  analyst_id: string;
  analyst_email: string;
  analyst_name: string | null;
  role: string;
  open_count: number;
  investigating_count: number;
  total_active: number;
  is_overloaded: boolean;
}

export interface WorkloadResponse {
  items: AnalystWorkloadItem[];
  total: number;
  max_workload: number;
}

export interface ReassignResponse {
  incident_id: string;
  old_assignee: string | null;
  new_assignee: string | null;
  reason: string;
}

export interface IncidentSLAStatus {
  incident_id: string;
  sla_policy_id: string | null;
  sla_policy_name: string | null;
  severity_level: string | null;
  response_time_minutes: number | null;
  resolution_time_minutes: number | null;
  deadline_response: string | null;
  deadline_resolution: string | null;
  first_response_at: string | null;
  resolution_at: string | null;
  breached: boolean;
  breaches: SLABreach[];
  response_remaining_seconds: number | null;
  resolution_remaining_seconds: number | null;
  response_status: "ok" | "warning" | "breached" | "achieved" | "no_policy";
  resolution_status: "ok" | "warning" | "breached" | "achieved" | "no_policy";
}

// ── Analytics / Workload types ──────────────────────────────────────────

export interface SeverityCounts {
  critical: number;
  high: number;
  medium: number;
  low: number;
}

export interface AnalystAnalyticsItem {
  analyst_id: string;
  analyst_email: string;
  analyst_name: string | null;
  role: string;
  total_active: number;
  open_count: number;
  investigating_count: number;
  severity_counts: SeverityCounts;
  avg_resolution_hours: number | null;
  resolved_count: number;
  active_within_sla: number;
  active_sla_at_risk: number;
  active_sla_breached: number;
  risk_level: "overloaded" | "normal" | "idle";
  is_overloaded: boolean;
  is_idle: boolean;
  last_active_at: string | null;
}

export interface WorkloadAnalyticsResponse {
  items: AnalystAnalyticsItem[];
  total: number;
  overloaded_count: number;
  idle_count: number;
  overload_threshold: number;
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
