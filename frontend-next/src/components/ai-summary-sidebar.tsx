"use client";

import { useState, useEffect, useCallback } from "react";
import {
  Sparkles,
  BrainCircuit,
  TrendingUp,
  Shield,
  AlertTriangle,
  Info,
  ChevronDown,
  ChevronRight,
  Bot,
  Lightbulb,
  Search,
  Target,
} from "lucide-react";
import { getInvestigation } from "@/lib/api";
import type { IncidentDetail } from "@/types";

interface AISummarySidebarProps {
  incidentId?: string | null;
}

function SummarySkeleton() {
  return (
    <div className="space-y-3 animate-pulse">
      <div className="h-3 w-3/4 rounded bg-soc-700/50" />
      <div className="h-3 w-full rounded bg-soc-700/50" />
      <div className="h-3 w-5/6 rounded bg-soc-700/50" />
      <div className="h-3 w-2/3 rounded bg-soc-700/50" />
    </div>
  );
}

export default function AISummarySidebar({ incidentId }: AISummarySidebarProps = {}) {
  const [expandedSection, setExpandedSection] = useState<string | null>(
    "insights",
  );
  const [incident, setIncident] = useState<IncidentDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const toggleSection = (id: string) => {
    setExpandedSection((prev) => (prev === id ? null : id));
  };

  const fetchIncident = useCallback(async (id: string) => {
    setLoading(true);
    setError(null);
    try {
      const data = await getInvestigation(id);
      setIncident(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load incident data",
      );
      setIncident(null);
    } finally {
      setLoading(false);
    }
  }, []);

  // Reset when incidentId becomes null / changes
  useEffect(() => {
    if (incidentId) {
      fetchIncident(incidentId);
    } else {
      setIncident(null);
      setError(null);
      setLoading(false);
    }
  }, [incidentId, fetchIncident]);

  const aiSummary = incident?.summaries?.find(
    (s) => s.summary_type === "ai",
  );

  const renderContent = () => {
    // No incident selected — show prompt
    if (!incidentId) {
      return (
        <div className="flex flex-col items-center justify-center py-16 text-center">
          <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-soc-800/60">
            <Target className="h-6 w-6 text-soc-500" />
          </div>
          <p className="text-sm font-medium text-soc-300">
            Select an incident
          </p>
          <p className="mt-1 text-xs text-soc-500">
            Click any incident row to view its AI analysis and insights here
          </p>
        </div>
      );
    }

    // Loading
    if (loading) {
      return (
        <div className="px-4 py-8">
          <div className="glass-panel rounded-xl p-3">
            <div className="flex items-start gap-2.5">
              <Sparkles className="mt-0.5 h-4 w-4 flex-shrink-0 text-amber-400" />
              <div className="flex-1">
                <h3 className="text-xs font-semibold text-soc-200">
                  Loading Analysis
                </h3>
                <SummarySkeleton />
              </div>
            </div>
          </div>
        </div>
      );
    }

    // Error
    if (error) {
      return (
        <div className="px-4 py-8">
          <div className="rounded-lg border border-red-500/20 bg-red-500/5 p-4 text-center">
            <AlertTriangle className="mx-auto mb-2 h-6 w-6 text-red-400/60" />
            <p className="text-xs text-red-300">{error}</p>
            <button
              onClick={() => incidentId && fetchIncident(incidentId)}
              className="mt-2 text-xs font-medium text-blue-400 hover:text-blue-300"
            >
              Retry
            </button>
          </div>
        </div>
      );
    }

    // No data returned
    if (!incident) {
      return (
        <div className="flex flex-col items-center justify-center py-16 text-center">
          <Search className="mb-2 h-6 w-6 text-soc-500" />
          <p className="text-xs text-soc-500">No incident data available</p>
        </div>
      );
    }

    return (
      <>
        {/* AI Summary section */}
        <div className="glass-panel rounded-xl p-3">
          <div className="flex items-start gap-2.5">
            <Sparkles className="mt-0.5 h-4 w-4 flex-shrink-0 text-amber-400" />
            <div>
              <h3 className="text-xs font-semibold text-soc-200">
                AI Analysis
              </h3>
              <p className="mt-1 text-xs font-medium text-soc-300">
                {incident.title}
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                    incident.status === "escalated"
                      ? "bg-red-500/10 text-red-400"
                      : incident.status === "under_investigation"
                      ? "bg-purple-500/10 text-purple-400"
                      : incident.status === "closed"
                      ? "bg-green-500/10 text-green-400"
                      : "bg-blue-500/10 text-blue-400"
                  }`}
                >
                  {incident.status.replace("_", " ")}
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-soc-700/40 px-2 py-0.5 text-[10px] font-medium text-soc-400">
                  <Shield className="h-3 w-3" />
                  {incident.severity}
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-soc-700/40 px-2 py-0.5 text-[10px] font-medium text-soc-400">
                  Score: {incident.triage_score?.toFixed(0) ?? "—"}
                </span>
              </div>

              {aiSummary ? (
                <div className="mt-3 rounded-lg bg-soc-800/40 p-3">
                  <p className="text-xs leading-relaxed text-soc-400">
                    {aiSummary.content}
                  </p>
                  {aiSummary.created_at && (
                    <p className="mt-2 text-[10px] text-soc-600">
                      Generated{" "}
                      {new Date(aiSummary.created_at).toLocaleString()}
                    </p>
                  )}
                </div>
              ) : (
                <div className="mt-3 flex items-center gap-2 rounded-lg bg-soc-800/30 p-3">
                  <Info className="h-3.5 w-3.5 flex-shrink-0 text-soc-500" />
                  <p className="text-xs text-soc-500">
                    No AI summary available for this incident yet.
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Decisions / Actions timeline */}
        {incident.decisions && incident.decisions.length > 0 && (
          <div>
            <button
              onClick={() => toggleSection("decisions")}
              className="flex w-full items-center justify-between rounded-lg px-1 py-2 text-xs font-semibold text-soc-300 transition-colors hover:text-soc-100"
            >
              <div className="flex items-center gap-2">
                <BrainCircuit className="h-4 w-4" />
                <span>
                  Analyst Actions ({incident.decisions.length})
                </span>
              </div>
              {expandedSection === "decisions" ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" />
              )}
            </button>

            {expandedSection === "decisions" && (
              <div className="mt-2 space-y-2">
                {incident.decisions.map((d) => (
                  <div
                    key={d.id}
                    className="rounded-lg border border-soc-700/40 bg-soc-800/40 p-3 transition-all duration-200 hover:border-soc-600/60"
                  >
                    <div className="flex items-center gap-2">
                      <div
                        className={`flex h-5 w-5 items-center justify-center rounded-full ${
                          d.action === "escalate"
                            ? "bg-red-500/15 text-red-400"
                            : d.action === "dismiss"
                            ? "bg-green-500/15 text-green-400"
                            : "bg-purple-500/15 text-purple-400"
                        }`}
                      >
                        {d.action === "escalate" ? (
                          <TrendingUp className="h-3 w-3" />
                        ) : d.action === "dismiss" ? (
                          <Lightbulb className="h-3 w-3" />
                        ) : (
                          <Shield className="h-3 w-3" />
                        )}
                      </div>
                      <span className="text-xs font-medium capitalize text-soc-200">
                        {d.action}
                      </span>
                    </div>
                    {d.reason && (
                      <p className="mt-1 text-[11px] leading-relaxed text-soc-500">
                        {d.reason}
                      </p>
                    )}
                    {d.created_at && (
                      <p className="mt-1 text-[10px] text-soc-600">
                        {new Date(d.created_at).toLocaleString()}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Entity summary */}
        {incident.entities && incident.entities.length > 0 && (
          <div className="glass-panel rounded-xl p-3">
            <div className="flex items-center gap-2">
              <Info className="h-3.5 w-3.5 text-blue-400" />
              <h3 className="text-xs font-semibold text-soc-200">
                Entities ({incident.entities.length})
              </h3>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {incident.entities.slice(0, 8).map((e) => (
                <span
                  key={e.id}
                  className="inline-block rounded-md bg-soc-700/30 px-2 py-0.5 text-[10px] font-medium text-soc-400"
                >
                  {e.value}
                </span>
              ))}
              {incident.entities.length > 8 && (
                <span className="inline-block rounded-md bg-soc-700/30 px-2 py-0.5 text-[10px] font-medium text-soc-500">
                  +{incident.entities.length - 8} more
                </span>
              )}
            </div>
          </div>
        )}

        {/* Alert count summary */}
        <div className="glass-panel rounded-xl p-3">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
            <h3 className="text-xs font-semibold text-soc-200">
              Alert Summary
            </h3>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-soc-500">
            This incident contains{" "}
            <strong className="text-soc-300">{incident.alert_count}</strong>{" "}
            alerts with a confidence score of{" "}
            <strong className="text-soc-300">
              {incident.confidence_score?.toFixed(0) ?? "—"}%
            </strong>
            . Triage level:{" "}
            <strong
              className={`${
                incident.triage_level === "critical"
                  ? "text-red-400"
                  : incident.triage_level === "high"
                  ? "text-orange-400"
                  : incident.triage_level === "medium"
                  ? "text-yellow-400"
                  : "text-soc-300"
              }`}
            >
              {incident.triage_level ?? "—"}
            </strong>
            .
          </p>
        </div>
      </>
    );
  };

  return (
    <div className="flex h-full flex-col bg-soc-900">
      {/* Sidebar header */}
      <div className="border-b border-soc-700/50 px-4 py-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-purple-600 to-indigo-600 shadow-lg shadow-purple-600/20">
            <Bot className="h-4 w-4 text-white" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-soc-100">AI Analyst</h2>
            <p className="text-[10px] text-soc-500">Explainable intelligence</p>
          </div>
        </div>
      </div>

      {/* Content area */}
      <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
        {renderContent()}
      </div>
    </div>
  );
}
