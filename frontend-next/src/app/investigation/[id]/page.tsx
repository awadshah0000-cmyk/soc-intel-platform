"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  AlertTriangle,
  Shield,
  Bot,
  Activity,
  ExternalLink,
  ChevronDown,
  ChevronRight,
  Clock,
  User,
  Target,
  Sparkles,
  TrendingUp,
  MessageSquare,
  Paperclip,
  Loader2,
  Siren,
  FileText,
  RefreshCw,
} from "lucide-react";
import type { IncidentDetail, Severity } from "@/types";
import { getInvestigation } from "@/lib/api";
import ActivityFeed from "@/components/activity-feed";
import WorkspaceToolbar from "@/components/workspace-toolbar";
import CommentsPanel from "@/components/comments-panel";
import AttachmentsPanel from "@/components/attachments-panel";
import { SLAPanel } from "@/components/sla-indicator";
import { EscalationPanel } from "@/components/escalation-panel";
import { WorkloadHeatmap } from "@/components/workload-heatmap";
import { alertWs } from "@/lib/websocket";

const SEVERITY_COLORS: Record<string, string> = {
  critical: "bg-severity-critical",
  high: "bg-severity-high",
  medium: "bg-severity-medium",
  low: "bg-severity-low",
};

const STATUS_BADGE: Record<string, string> = {
  open: "border-blue-500/30 bg-blue-500/10 text-blue-400",
  under_investigation: "border-purple-500/30 bg-purple-500/10 text-purple-400",
  escalated: "border-red-500/30 bg-red-500/10 text-red-400",
  closed: "border-green-500/30 bg-green-500/10 text-green-400",
};

const STATUS_LABELS: Record<string, string> = {
  open: "Open",
  under_investigation: "Investigating",
  escalated: "Escalated",
  closed: "Closed",
};

function InfoRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between border-b border-soc-700/30 py-2">
      <span className="text-xs text-soc-400">{label}</span>
      <span className="text-xs font-medium text-soc-200">{value}</span>
    </div>
  );
}

function ScoreBar({ score }: { score: number }) {
  const color =
    score >= 80
      ? "bg-severity-critical"
      : score >= 55
      ? "bg-severity-high"
      : score >= 25
      ? "bg-severity-medium"
      : "bg-severity-low";

  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-full max-w-[120px] overflow-hidden rounded-full bg-soc-700">
        <div
          className={`h-full rounded-full transition-all ${color}`}
          style={{ width: `${Math.min(score, 100)}%` }}
        />
      </div>
      <span className="text-xs font-medium text-soc-300">{score.toFixed(0)}%</span>
    </div>
  );
}

export default function InvestigationPage() {
  const params = useParams();
  const router = useRouter();
  const incidentId = params.id as string;

  const [incident, setIncident] = useState<IncidentDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedAlert, setExpandedAlert] = useState<string | null>(null);
  const [rightTab, setRightTab] = useState<"comments" | "attachments">("comments");
  const [refreshKey, setRefreshKey] = useState(0);
  const [wsConnected, setWsConnected] = useState(false);

  // ── Fetch investigation data ──────────────────────────────────
  const fetchIncident = useCallback(async () => {
    if (!incidentId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await getInvestigation(incidentId);
      setIncident(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load investigation");
    } finally {
      setLoading(false);
    }
  }, [incidentId]);

  useEffect(() => {
    fetchIncident();
  }, [fetchIncident, refreshKey]);

  // ── Real-time WebSocket updates ────────────────────────────────
  useEffect(() => {
    alertWs.connect();
    setWsConnected(alertWs.isConnected);

    const unsub = alertWs.subscribe((event: any) => {
      // Refresh on relevant events for this incident
      const incidentMatch = event.payload?.incident_id === incidentId;
      if (!incidentMatch && !event.payload?.incident_id) return;

      const relevantEvents = [
        "comment.created",
        "comment.updated",
        "comment.deleted",
        "attachment.uploaded",
        "attachment.deleted",
        "incident.updated",
        "incident.status_changed",
        "incident.assigned",
        "incident.reassigned",
        "incident.claimed",
        "activity.created",
        "sla.breach.created",
        "escalation.triggered",
      ];

      if (relevantEvents.includes(event.event)) {
        // Debounce: only re-fetch if it's been at least 2 seconds
        setRefreshKey((k) => k + 1);
      }
    });

    const interval = setInterval(() => {
      setWsConnected(alertWs.isConnected);
    }, 5000);

    return () => {
      unsub();
      clearInterval(interval);
    };
  }, [incidentId]);

  const handleIncidentUpdated = useCallback((updated: IncidentDetail) => {
    setIncident(updated);
  }, []);

  const triggerRefresh = useCallback(() => {
    setRefreshKey((k) => k + 1);
  }, []);

  // ── Loading state ──────────────────────────────────────────────
  if (loading && !incident) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-soc-900">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-soc-600 border-t-blue-500" />
          <p className="text-sm text-soc-400">Loading workspace...</p>
        </div>
      </div>
    );
  }

  // ── Error state ────────────────────────────────────────────────
  if (error && !incident) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-soc-900">
        <AlertTriangle className="h-10 w-10 text-red-500/60" />
        <p className="text-sm text-red-400/80">{error}</p>
        <button
          onClick={() => router.back()}
          className="rounded-lg border border-soc-700/50 px-4 py-2 text-xs text-soc-400 hover:border-soc-600 hover:text-soc-200"
        >
          Go Back
        </button>
      </div>
    );
  }

  if (!incident) return null;

  return (
    <div className="min-h-screen bg-soc-900">
      {/* ═══════════════════════════════════════════════════════════ */}
      {/* HEADER                                                   */}
      {/* ═══════════════════════════════════════════════════════════ */}
      <header className="glass-panel sticky top-0 z-20 border-b border-soc-700/50 px-6 py-2.5">
        <div className="mx-auto flex max-w-full items-center justify-between">
          <div className="flex items-center gap-3">
            <button
              onClick={() => router.push("/")}
              className="rounded-lg border border-soc-700/50 p-1.5 text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200"
            >
              <ArrowLeft className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2">
              <Shield className="h-5 w-5 text-blue-400" />
              <h1 className="text-sm font-semibold text-soc-100">Investigation</h1>
            </div>
            <span className="rounded-full bg-soc-800/80 px-2.5 py-0.5 text-[10px] text-soc-400 font-mono">
              {incident.id.slice(0, 8)}...
            </span>

            {/* Live indicator */}
            <div className="flex items-center gap-1.5 ml-2">
              <span
                className={`inline-block h-1.5 w-1.5 rounded-full ${
                  wsConnected
                    ? "bg-emerald-400 shadow-[0_0_4px_rgba(52,211,153,0.5)]"
                    : "bg-soc-500"
                }`}
              />
              <span className="text-[10px] text-soc-500">
                {wsConnected ? "Live" : "Offline"}
              </span>
            </div>
          </div>

          {/* Right header actions */}
          <div className="flex items-center gap-2">
            <button
              onClick={triggerRefresh}
              className="rounded-lg border border-soc-700/50 p-1.5 text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200"
              title="Refresh"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </header>

      {/* ═══════════════════════════════════════════════════════════ */}
      {/* TOOLBAR — Assignment, Status, Quick Actions               */}
      {/* ═══════════════════════════════════════════════════════════ */}
      <div className="glass-panel mx-6 mt-4 rounded-xl border border-soc-700/50 px-5 py-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2 min-w-0 flex-1">
            <span
              className={`inline-block h-2.5 w-2.5 flex-shrink-0 rounded-full ${
                SEVERITY_COLORS[incident.severity] || "bg-soc-500"
              }`}
            />
            <h2 className="text-base font-semibold text-soc-100 truncate">
              {incident.title}
            </h2>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium flex-shrink-0 ${
                STATUS_BADGE[incident.status] || "border-soc-600 text-soc-400"
              }`}
            >
              {STATUS_LABELS[incident.status] || incident.status}
            </span>
          </div>

          <WorkspaceToolbar
            incident={incident}
            onIncidentUpdated={handleIncidentUpdated}
          />
        </div>

        {incident.description && (
          <p className="mt-2 text-xs text-soc-400 line-clamp-2">{incident.description}</p>
        )}
      </div>

      {/* ═══════════════════════════════════════════════════════════ */}
      {/* THREE-COLUMN LAYOUT                                       */}
      {/* ═══════════════════════════════════════════════════════════ */}
      <div className="mx-6 mt-4 mb-8 grid gap-4 xl:grid-cols-12">
        
        {/* ── LEFT COLUMN (3/12): Activity Feed ─────────────────── */}
        <div className="xl:col-span-3 space-y-4">
          <div className="glass-panel rounded-xl overflow-hidden">
            <ActivityFeed incidentId={incidentId} refreshKey={refreshKey} />
          </div>

          {/* AI Summary Quick View */}
          {incident.summaries.length > 0 && (
            <div className="glass-panel rounded-xl p-4">
              <div className="flex items-center gap-2 mb-2">
                <Sparkles className="h-4 w-4 text-amber-400" />
                <h3 className="text-xs font-semibold text-soc-100">AI Summary</h3>
              </div>
              {incident.summaries.slice(0, 1).map((s) => (
                <div key={s.id}>
                  <p className="text-xs leading-relaxed text-soc-400 line-clamp-6">
                    {s.content}
                  </p>
                  {s.created_at && (
                    <p className="mt-1 text-[10px] text-soc-600">
                      Generated {new Date(s.created_at).toLocaleString()}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* ── CENTER COLUMN (5/12): Incident Details + Alerts + Entities ── */}
        <div className="xl:col-span-5 space-y-4">
          {/* Key Metrics */}
          <div className="glass-panel rounded-xl overflow-hidden">
            <div className="grid grid-cols-4 divide-x divide-soc-700/30">
              <div className="px-4 py-3 text-center">
                <p className="text-xl font-bold text-soc-100">{incident.alert_count}</p>
                <p className="text-[10px] text-soc-400 mt-0.5">Alerts</p>
              </div>
              <div className="px-4 py-3 text-center">
                <p className="text-xl font-bold text-soc-100">{incident.entities.length}</p>
                <p className="text-[10px] text-soc-400 mt-0.5">Entities</p>
              </div>
              <div className="px-4 py-3 text-center">
                <p className="text-xl font-bold text-soc-100">{incident.decisions.length}</p>
                <p className="text-[10px] text-soc-400 mt-0.5">Decisions</p>
              </div>
              <div className="px-4 py-3 text-center">
                <p className="text-xl font-bold text-soc-100">{incident.triage_level || "—"}</p>
                <p className="text-[10px] text-soc-400 mt-0.5">Triage</p>
              </div>
            </div>
          </div>

          {/* Triage Score */}
          <div className="glass-panel rounded-xl p-4">
            <div className="flex items-center gap-2 mb-2">
              <TrendingUp className="h-4 w-4 text-blue-400" />
              <h3 className="text-xs font-semibold text-soc-100">Triage Assessment</h3>
            </div>
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs text-soc-400">Confidence Score</span>
                <ScoreBar score={incident.confidence_score ?? 0} />
              </div>
              <InfoRow label="Triage Level" value={incident.triage_level || "—"} />
              <InfoRow label="Severity" value={incident.severity} />
              <InfoRow label="Assignee" value={incident.assigned_to?.display_name || incident.assigned_to?.email || "Unassigned"} />
              <InfoRow label="Created" value={incident.created_at ? new Date(incident.created_at).toLocaleDateString() : "—"} />
              <InfoRow label="Updated" value={incident.updated_at ? new Date(incident.updated_at).toLocaleDateString() : "—"} />
            </div>
          </div>

          {/* Linked Alerts */}
          <div className="glass-panel rounded-xl overflow-hidden">
            <div className="border-b border-soc-700/50 px-5 py-3">
              <div className="flex items-center gap-2">
                <Siren className="h-4 w-4 text-blue-400" />
                <h3 className="text-sm font-semibold text-soc-100">Linked Alerts</h3>
                <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs text-soc-400">
                  {incident.alerts.length}
                </span>
              </div>
            </div>

            <div className="divide-y divide-soc-700/30 max-h-[480px] overflow-y-auto">
              {incident.alerts.map((alert) => (
                <div key={alert.id}>
                  <button
                    onClick={() =>
                      setExpandedAlert(expandedAlert === alert.id ? null : alert.id)
                    }
                    className="flex w-full items-center justify-between px-5 py-3 text-left hover:bg-soc-700/10 transition-colors"
                  >
                    <div className="flex items-center gap-3 min-w-0 flex-1">
                      <span
                        className={`inline-block h-2 w-2 flex-shrink-0 rounded-full ${
                          SEVERITY_COLORS[alert.severity] || "bg-soc-500"
                        }`}
                      />
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium text-soc-100 truncate">
                          {alert.title || alert.source}
                        </p>
                        <p className="text-xs text-soc-500">
                          {alert.source} · {alert.fingerprint?.slice(0, 12)}...
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-3 flex-shrink-0">
                      <span className="text-xs text-soc-400">{alert.severity}</span>
                      {expandedAlert === alert.id ? (
                        <ChevronDown className="h-4 w-4 text-soc-400" />
                      ) : (
                        <ChevronRight className="h-4 w-4 text-soc-400" />
                      )}
                    </div>
                  </button>

                  {expandedAlert === alert.id && (
                    <div className="border-t border-soc-700/30 bg-soc-800/30 px-5 py-3 space-y-2">
                      <InfoRow label="Source" value={alert.source} />
                      <InfoRow label="Severity" value={alert.severity} />
                      <InfoRow label="Status" value={alert.status} />
                      <InfoRow label="Score" value={<ScoreBar score={alert.confidence_score ?? 0} />} />
                      <InfoRow label="Fingerprint" value={alert.fingerprint?.slice(0, 20) || "—"} />
                      <InfoRow
                        label="Created"
                        value={
                          alert.created_at
                            ? new Date(alert.created_at).toLocaleString()
                            : "—"
                        }
                      />
                    </div>
                  )}
                </div>
              ))}

              {incident.alerts.length === 0 && (
                <div className="flex items-center justify-center py-8">
                  <p className="text-sm text-soc-500">No alerts linked to this incident</p>
                </div>
              )}
            </div>
          </div>

          {/* Entity Panel */}
          <div className="glass-panel rounded-xl overflow-hidden">
            <div className="border-b border-soc-700/50 px-5 py-3">
              <div className="flex items-center gap-2">
                <Target className="h-4 w-4 text-emerald-400" />
                <h3 className="text-sm font-semibold text-soc-100">Entities</h3>
                <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs text-soc-400">
                  {incident.entities.length}
                </span>
              </div>
            </div>
            <div className="divide-y divide-soc-700/30 max-h-64 overflow-y-auto">
              {incident.entities.map((entity) => (
                <button
                  key={entity.id}
                  onClick={() => router.push(`/entities/${entity.id}`)}
                  className="flex w-full items-center justify-between px-5 py-2.5 text-left transition-colors hover:bg-soc-700/20"
                >
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-medium text-soc-200 truncate">
                      {entity.value}
                    </p>
                    <p className="text-[10px] text-soc-500">{entity.entity_type}</p>
                  </div>
                  <div className="flex items-center gap-1.5 flex-shrink-0">
                    <span className="text-[10px] text-soc-500">
                      {entity.alert_ids.length} alerts
                    </span>
                    <ExternalLink className="h-3 w-3 text-soc-500" />
                  </div>
                </button>
              ))}
              {incident.entities.length === 0 && (
                <div className="px-5 py-6 text-center">
                  <p className="text-xs text-soc-500">No entities extracted</p>
                </div>
              )}
            </div>
          </div>

          {/* Decisions History */}
          {incident.decisions.length > 0 && (
            <div className="glass-panel rounded-xl overflow-hidden">
              <div className="border-b border-soc-700/50 px-5 py-3">
                <div className="flex items-center gap-2">
                  <FileText className="h-4 w-4 text-amber-400" />
                  <h3 className="text-sm font-semibold text-soc-100">Decision History</h3>
                </div>
              </div>
              <div className="divide-y divide-soc-700/30 max-h-48 overflow-y-auto">
                {incident.decisions.map((decision) => (
                  <div key={decision.id} className="px-5 py-2.5">
                    <div className="flex items-center gap-2">
                      <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-[10px] font-medium text-soc-300">
                        {decision.action}
                      </span>
                      <span className="text-[10px] text-soc-500">{decision.analyst_id}</span>
                    </div>
                    {decision.reason && (
                      <p className="mt-1 text-xs text-soc-400">{decision.reason}</p>
                    )}
                    {decision.created_at && (
                      <p className="mt-0.5 text-[10px] text-soc-600">
                        {new Date(decision.created_at).toLocaleString()}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* ── RIGHT COLUMN (4/12): Comments & Attachments (tabbed) ── */}
        <div className="xl:col-span-4 space-y-4">
          <div className="glass-panel rounded-xl overflow-hidden flex flex-col" style={{ maxHeight: "calc(100vh - 240px)" }}>
            {/* Tabs */}
            <div className="flex border-b border-soc-700/50">
              <button
                onClick={() => setRightTab("comments")}
                className={`flex-1 flex items-center justify-center gap-2 px-4 py-2.5 text-xs font-medium transition-colors ${
                  rightTab === "comments"
                    ? "text-cyan-400 border-b-2 border-cyan-400 bg-cyan-500/5"
                    : "text-soc-500 hover:text-soc-300"
                }`}
              >
                <MessageSquare className="h-3.5 w-3.5" />
                Comments
              </button>
              <button
                onClick={() => setRightTab("attachments")}
                className={`flex-1 flex items-center justify-center gap-2 px-4 py-2.5 text-xs font-medium transition-colors ${
                  rightTab === "attachments"
                    ? "text-orange-400 border-b-2 border-orange-400 bg-orange-500/5"
                    : "text-soc-500 hover:text-soc-300"
                }`}
              >
                <Paperclip className="h-3.5 w-3.5" />
                Evidence
              </button>
            </div>

            {/* Tab content */}
            <div className="flex-1 overflow-hidden min-h-0">
              {rightTab === "comments" ? (
                <CommentsPanel
                  incidentId={incidentId}
                  refreshKey={refreshKey}
                  onRefresh={triggerRefresh}
                />
              ) : (
                <AttachmentsPanel
                  incidentId={incidentId}
                  refreshKey={refreshKey}
                  onRefresh={triggerRefresh}
                />
              )}
            </div>
          </div>

          {/* SLA Status Panel */}
          <SLAPanel incidentId={incidentId} />

          {/* Escalation Status Panel */}
          <EscalationPanel incidentId={incidentId} />

          {/* Workload Analytics Heatmap */}
          <WorkloadHeatmap />

          {/* Quick Stats */}
          <div className="glass-panel rounded-xl p-4">
            <div className="grid grid-cols-2 gap-4">
              <div className="text-center">
                <p className="text-lg font-bold text-soc-100">{incident.summaries.length}</p>
                <p className="text-[10px] text-soc-500">AI Summaries</p>
              </div>
              <div className="text-center">
                <p className="text-lg font-bold text-soc-100">
                  {incident.alerts.filter((a) => a.confidence_score && a.confidence_score >= 80).length}
                </p>
                <p className="text-[10px] text-soc-500">Critical Alerts</p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
