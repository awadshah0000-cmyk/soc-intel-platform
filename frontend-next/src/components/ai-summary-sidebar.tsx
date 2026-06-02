"use client";

import { useState, useEffect, useCallback } from "react";
import { Sparkles, Loader2, AlertCircle, FileText } from "lucide-react";
import { getInvestigation } from "@/lib/api";
import type { IncidentDetail } from "@/types";

interface AISummarySidebarProps {
  incidentId: string | null;
}

function formatTimeAgo(dateStr: string | null): string {
  if (!dateStr) return "";
  const now = Date.now();
  const date = new Date(dateStr).getTime();
  const diffMs = now - date;
  const diffSec = Math.floor(diffMs / 1000);
  if (diffSec < 60) return "just now";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDays = Math.floor(diffHr / 24);
  if (diffDays < 7) return `${diffDays}d ago`;
  return new Date(dateStr).toLocaleDateString();
}

export default function AISummarySidebar({ incidentId }: AISummarySidebarProps) {
  const [incident, setIncident] = useState<IncidentDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchSummary = useCallback(async () => {
    if (!incidentId) {
      setIncident(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await getInvestigation(incidentId);
      setIncident(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load summary");
    } finally {
      setLoading(false);
    }
  }, [incidentId]);

  useEffect(() => {
    fetchSummary();
  }, [fetchSummary]);

  const aiSummary = incident?.summaries?.find((s) => s.summary_type === "ai");
  const decisionCount = incident?.decisions?.length ?? 0;
  const entityCount = incident?.entities?.length ?? 0;
  const alertCount = incident?.alert_count ?? 0;

  if (!incidentId) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-6 text-center">
        <Sparkles className="mb-3 h-8 w-8 text-soc-600" />
        <p className="text-sm text-soc-500">Select an incident</p>
        <p className="mt-1 text-xs text-soc-600">
          AI summaries will appear here
        </p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="border-b border-soc-700/50 px-5 py-4">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-amber-400" />
          <h2 className="text-sm font-semibold text-soc-100">AI Summary</h2>
        </div>
        {incident && (
          <p className="mt-1 text-xs text-soc-400 truncate">{incident.title}</p>
        )}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto">
        {loading ? (
          <div className="flex items-center justify-center py-12">
            <Loader2 className="h-6 w-6 animate-spin text-soc-500" />
          </div>
        ) : error ? (
          <div className="flex flex-col items-center px-5 py-8 text-center">
            <AlertCircle className="mb-2 h-6 w-6 text-red-500/60" />
            <p className="text-xs text-red-400/70">{error}</p>
            <button
              onClick={fetchSummary}
              className="mt-3 text-xs text-blue-400 hover:text-blue-300"
            >
              Retry
            </button>
          </div>
        ) : !incident ? null : (
          <div className="divide-y divide-soc-700/30">
            {/* AI Summary */}
            {aiSummary ? (
              <div className="px-5 py-4">
                <div className="flex items-center gap-2 mb-2">
                  <FileText className="h-3.5 w-3.5 text-amber-400" />
                  <h3 className="text-[11px] font-semibold uppercase tracking-wider text-soc-400">
                    Analysis
                  </h3>
                </div>
                <p className="text-xs leading-relaxed text-soc-300 whitespace-pre-wrap">
                  {aiSummary.content}
                </p>
                {aiSummary.created_at && (
                  <p className="mt-2 text-[10px] text-soc-600">
                    Generated {formatTimeAgo(aiSummary.created_at)}
                  </p>
                )}
              </div>
            ) : (
              <div className="px-5 py-8 text-center">
                <Sparkles className="mx-auto mb-2 h-6 w-6 text-soc-600" />
                <p className="text-xs text-soc-500">No AI summary yet</p>
                <p className="mt-1 text-[10px] text-soc-600">
                  Summary is generated asynchronously after the first view
                </p>
              </div>
            )}

            {/* Quick Stats */}
            <div className="px-5 py-4">
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-soc-400 mb-3">
                Case Overview
              </h3>
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-soc-400">Status</span>
                  <span className="text-xs font-medium text-soc-200 capitalize">
                    {incident.status.replace("_", " ")}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-xs text-soc-400">Severity</span>
                  <span className="text-xs font-medium text-soc-200 capitalize">
                    {incident.severity}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-xs text-soc-400">Alerts</span>
                  <span className="text-xs font-medium text-soc-200">{alertCount}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-xs text-soc-400">Entities</span>
                  <span className="text-xs font-medium text-soc-200">{entityCount}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-xs text-soc-400">Decisions</span>
                  <span className="text-xs font-medium text-soc-200">{decisionCount}</span>
                </div>
                {incident.triage_score != null && (
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-soc-400">Triage Score</span>
                    <span className="text-xs font-medium text-soc-200">
                      {incident.triage_score.toFixed(0)}%
                    </span>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
