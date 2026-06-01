"use client";

import { useState, useEffect } from "react";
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
  Siren,
} from "lucide-react";
import type { IncidentDetail, Severity } from "@/types";
import { getInvestigation } from "@/lib/api";
import ActivityFeed from "@/components/activity-feed";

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

  useEffect(() => {
    if (!incidentId) return;
    setLoading(true);
    setError(null);
    getInvestigation(incidentId)
      .then(setIncident)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load investigation"))
      .finally(() => setLoading(false));
  }, [incidentId]);

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-soc-900">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-soc-600 border-t-blue-500" />
      </div>
    );
  }

  if (error) {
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
      {/* Header */}
      <header className="glass-panel sticky top-0 z-20 border-b border-soc-700/50 px-6 py-3">
        <div className="mx-auto flex max-w-7xl items-center justify-between">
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
          </div>
          <span className="rounded-full bg-soc-800/80 px-3 py-1 text-xs text-soc-400">
            {incident.id.slice(0, 8)}...
          </span>
        </div>
      </header>

      <div className="mx-auto max-w-7xl space-y-6 p-6">
        {/* Incident Overview */}
        <div className="glass-panel rounded-xl overflow-hidden">
          <div className="border-b border-soc-700/50 px-6 py-4">
            <div className="flex items-start justify-between">
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <span
                    className={`inline-block h-2 w-2 rounded-full ${SEVERITY_COLORS[incident.severity] || "bg-soc-500"}`}
                  />
                  <span
                    className={`inline-block rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${STATUS_BADGE[incident.status] || "border-soc-600 text-soc-400"}`}
                  >
                    {STATUS_LABELS[incident.status] || incident.status}
                  </span>
                  <span className="text-xs capitalize text-soc-400">{incident.severity}</span>
                </div>
                <h2 className="text-lg font-bold text-soc-100 truncate">{incident.title}</h2>
                {incident.description && (
                  <p className="mt-1 text-xs text-soc-400">{incident.description}</p>
                )}
              </div>
            </div>
          </div>

          {/* Key metrics */}
          <div className="grid grid-cols-2 md:grid-cols-4 divide-x divide-soc-700/30">
            <div className="px-6 py-4 text-center">
              <p className="text-2xl font-bold text-soc-100">{incident.alert_count}</p>
              <p className="text-xs text-soc-400 mt-0.5">Total Alerts</p>
            </div>
            <div className="px-6 py-4 text-center">
              <p className="text-2xl font-bold text-soc-100">{incident.entities.length}</p>
              <p className="text-xs text-soc-400 mt-0.5">Entities</p>
            </div>
            <div className="px-6 py-4 text-center">
              <p className="text-2xl font-bold text-soc-100">{incident.decisions.length}</p>
              <p className="text-xs text-soc-400 mt-0.5">Decisions</p>
            </div>
            <div className="px-6 py-4 text-center">
              <p className="text-lg font-bold text-soc-100">{incident.triage_level || "—"}</p>
              <p className="text-xs text-soc-400 mt-0.5">Triage Level</p>
            </div>
          </div>
        </div>

        {/* Main grid: Alerts + Sidebar */}
        <div className="grid gap-6 lg:grid-cols-3">
          {/* Alerts list — 2/3 width */}
          <div className="lg:col-span-2 space-y-4">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-blue-400" />
              <h3 className="text-sm font-semibold text-soc-100">Linked Alerts</h3>
              <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs text-soc-400">
                {incident.alerts.length}
              </span>
            </div>

            {incident.alerts.map((alert) => (
              <div
                key={alert.id}
                className="glass-panel rounded-xl overflow-hidden transition-all hover:border-soc-600"
              >
                <button
                  onClick={() =>
                    setExpandedAlert(expandedAlert === alert.id ? null : alert.id)
                  }
                  className="flex w-full items-center justify-between px-5 py-3 text-left"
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
                  <div className="border-t border-soc-700/30 px-5 py-3 space-y-2">
                    <InfoRow label="Source" value={alert.source} />
                    <InfoRow label="Severity" value={alert.severity} />
                    <InfoRow label="Status" value={alert.status} />
                    <InfoRow
                      label="Score"
                      value={
                        <ScoreBar score={alert.confidence_score ?? 0} />
                      }
                    />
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
              <div className="glass-panel rounded-xl flex items-center justify-center py-12">
                <p className="text-sm text-soc-500">No alerts linked to this incident</p>
              </div>
            )}
          </div>

          {/* Sidebar panel — 1/3 width */}
          <div className="space-y-4">
            {/* Activity Feed — unified timeline, comments, attachments */}
            <ActivityFeed incidentId={incidentId} />

            {/* Entities */}
            <div className="glass-panel rounded-xl overflow-hidden">
              <div className="border-b border-soc-700/50 px-4 py-3">
                <div className="flex items-center gap-2">
                  <Target className="h-4 w-4 text-emerald-400" />
                  <h3 className="text-xs font-semibold text-soc-100">Entities</h3>
                </div>
              </div>
              <div className="divide-y divide-soc-700/30 max-h-64 overflow-y-auto">
                {incident.entities.map((entity) => (
                  <button
                    key={entity.id}
                    onClick={() => router.push(`/entities/${entity.id}`)}
                    className="flex w-full items-center justify-between px-4 py-2.5 text-left transition-colors hover:bg-soc-700/20"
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
                  <div className="px-4 py-6 text-center">
                    <p className="text-xs text-soc-500">No entities extracted</p>
                  </div>
                )}
              </div>
            </div>

            {/* Decisions */}
            <div className="glass-panel rounded-xl overflow-hidden">
              <div className="border-b border-soc-700/50 px-4 py-3">
                <div className="flex items-center gap-2">
                  <Activity className="h-4 w-4 text-amber-400" />
                  <h3 className="text-xs font-semibold text-soc-100">Decisions</h3>
                </div>
              </div>
              <div className="divide-y divide-soc-700/30 max-h-48 overflow-y-auto">
                {incident.decisions.map((decision) => (
                  <div key={decision.id} className="px-4 py-2.5">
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
                {incident.decisions.length === 0 && (
                  <div className="px-4 py-6 text-center">
                    <p className="text-xs text-soc-500">No decisions recorded</p>
                  </div>
                )}
              </div>
            </div>

            {/* AI Summaries */}
            <div className="glass-panel rounded-xl overflow-hidden">
              <div className="border-b border-soc-700/50 px-4 py-3">
                <div className="flex items-center gap-2">
                  <Bot className="h-4 w-4 text-purple-400" />
                  <h3 className="text-xs font-semibold text-soc-100">AI Summaries</h3>
                </div>
              </div>
              <div className="divide-y divide-soc-700/30 max-h-64 overflow-y-auto">
                {incident.summaries.map((summary) => (
                  <div key={summary.id} className="px-4 py-3">
                    <div className="flex items-center gap-1.5 mb-1.5">
                      <Sparkles className="h-3 w-3 text-amber-400" />
                      <span className="text-[10px] font-medium text-amber-400/80 uppercase tracking-wider">
                        {summary.summary_type} · AI Generated
                      </span>
                    </div>
                    <p className="text-xs leading-relaxed text-soc-300">{summary.content}</p>
                    {summary.created_at && (
                      <p className="mt-1.5 text-[10px] text-soc-600">
                        {new Date(summary.created_at).toLocaleString()}
                      </p>
                    )}
                  </div>
                ))}
                {incident.summaries.length === 0 && (
                  <div className="px-4 py-6 text-center">
                    <p className="text-xs text-soc-500">No AI summaries available</p>
                  </div>
                )}
              </div>
            </div>

            {/* Triage Score Breakdown */}
            <div className="glass-panel rounded-xl p-4">
              <div className="flex items-center gap-2 mb-3">
                <TrendingUp className="h-4 w-4 text-blue-400" />
                <h3 className="text-xs font-semibold text-soc-100">Triage Score</h3>
              </div>
              <ScoreBar score={incident.triage_score ?? 0} />
              <p className="mt-2 text-xs text-soc-400">
                Triage level: <span className="font-medium text-soc-200">{incident.triage_level || "—"}</span>
              </p>
              <InfoRow
                label="Created"
                value={
                  incident.created_at
                    ? new Date(incident.created_at).toLocaleDateString()
                    : "—"
                }
              />
              <InfoRow
                label="Updated"
                value={
                  incident.updated_at
                    ? new Date(incident.updated_at).toLocaleDateString()
                    : "—"
                }
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
