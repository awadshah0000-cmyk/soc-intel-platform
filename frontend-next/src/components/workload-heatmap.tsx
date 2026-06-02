"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import {
  AlertTriangle,
  RefreshCw,
  User,
  ChevronDown,
  ChevronRight,
  Activity,
  Clock,
  TrendingUp,
  Flame,
  X,
} from "lucide-react";
import type { AnalystAnalyticsItem } from "@/types";
import { getWorkloadAnalytics } from "@/lib/api";
import { alertWs } from "@/lib/websocket";

// ── Severity cell colors (heatmap intensity) ─────────────────────────

const SEVERITY_HEAT_COLORS: Record<string, string> = {
  critical: "bg-red-500/30 text-red-200 border-red-500/20",
  high: "bg-orange-500/25 text-orange-200 border-orange-500/20",
  medium: "bg-yellow-500/20 text-yellow-200 border-yellow-500/15",
  low: "bg-emerald-500/15 text-emerald-200 border-emerald-500/10",
};

// ── Risk level chip styles ───────────────────────────────────────────

const RISK_STYLES: Record<string, string> = {
  overloaded: "bg-red-500/15 text-red-400 border-red-500/25",
  normal: "bg-emerald-500/10 text-emerald-400 border-emerald-500/15",
  idle: "bg-soc-600/20 text-soc-400 border-soc-500/20",
};

// ── Sub-components ───────────────────────────────────────────────────

function RiskBadge({ level }: { level: string }) {
  const style = RISK_STYLES[level] || RISK_STYLES.normal;
  const icon =
    level === "overloaded" ? (
      <Flame className="h-2.5 w-2.5" />
    ) : level === "idle" ? (
      <Clock className="h-2.5 w-2.5" />
    ) : (
      <Activity className="h-2.5 w-2.5" />
    );

  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 text-[10px] font-medium ${style}`}
    >
      {icon}
      {level}
    </span>
  );
}

function RoleBadge({ role }: { role: string }) {
  const colors: Record<string, string> = {
    admin: "border-purple-500/30 bg-purple-500/10 text-purple-400",
    manager: "border-blue-500/30 bg-blue-500/10 text-blue-400",
    analyst: "border-cyan-500/30 bg-cyan-500/10 text-cyan-400",
    viewer: "border-soc-500/30 bg-soc-500/10 text-soc-400",
  };

  return (
    <span
      className={`inline-flex items-center rounded-full border px-1.5 py-0.5 text-[10px] font-medium ${
        colors[role] || "border-soc-600 text-soc-400"
      }`}
    >
      {role}
    </span>
  );
}

function SLAIndicator({ within, atRisk, breached }: { within: number; atRisk: number; breached: number }) {
  const total = within + atRisk + breached;
  if (total === 0) return <span className="text-[10px] text-soc-500">—</span>;

  return (
    <div className="flex items-center gap-1.5">
      <div className="flex h-1.5 w-16 overflow-hidden rounded-full bg-soc-700">
        {within > 0 && (
          <div
            className="bg-emerald-500/60 transition-all"
            style={{ width: `${(within / total) * 100}%` }}
          />
        )}
        {atRisk > 0 && (
          <div
            className="bg-amber-500/60 transition-all"
            style={{ width: `${(atRisk / total) * 100}%` }}
          />
        )}
        {breached > 0 && (
          <div
            className="bg-red-500/60 transition-all"
            style={{ width: `${(breached / total) * 100}%` }}
          />
        )}
      </div>
      <span className="text-[10px] text-soc-500 tabular-nums">
        {breached > 0 && <span className="text-red-400">{breached}</span>}
        {breached > 0 && atRisk > 0 && <span className="text-soc-600">/</span>}
        {atRisk > 0 && <span className="text-amber-400">{atRisk}</span>}
      </span>
    </div>
  );
}

// ── Heatmap cell ─────────────────────────────────────────────────────

function HeatCell({ count, severity }: { count: number; severity: string }) {
  const color = SEVERITY_HEAT_COLORS[severity] || "bg-soc-700/30 text-soc-400";
  return (
    <span
      className={`inline-flex items-center justify-center rounded border px-2 py-1 text-xs font-medium tabular-nums ${color}`}
    >
      {count}
    </span>
  );
}

// ── Main component ───────────────────────────────────────────────────

const SEVERITY_OPTIONS = [
  { value: null as string | null, label: "All" },
  { value: "critical", label: "Critical" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

const TEAM_OPTIONS = [
  { value: null as string | null, label: "All Teams" },
  { value: "admin", label: "Admin" },
  { value: "manager", label: "Manager" },
  { value: "analyst", label: "Analyst" },
];

const WORKLOAD_REFRESH_EVENTS = [
  "incident.updated",
  "incident.status_changed",
  "incident.assigned",
  "incident.reassigned",
  "incident.claimed",
  "incident.created",
  "sla.breach.created",
];

export function WorkloadHeatmap() {
  const [items, setItems] = useState<AnalystAnalyticsItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [severityFilter, setSeverityFilter] = useState<string | null>(null);
  const [teamFilter, setTeamFilter] = useState<string | null>(null);
  const [overloadThreshold, setOverloadThreshold] = useState(10);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const fetchAnalytics = useCallback(async () => {
    setError(null);
    try {
      const data = await getWorkloadAnalytics({
        severity: severityFilter || undefined,
        team: teamFilter || undefined,
      });
      setItems(data.items);
      setOverloadThreshold(data.overload_threshold);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analytics");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [severityFilter, teamFilter]);

  useEffect(() => {
    fetchAnalytics();
  }, [fetchAnalytics]);

  // ── Real-time WebSocket updates ─────────────────────────────────
  useEffect(() => {
    // Only subscribe if the panel is expanded
    if (!expanded) return;

    const unsub = alertWs.subscribe((event) => {
      if (!WORKLOAD_REFRESH_EVENTS.includes(event.event)) return;

      // Debounce: avoid re-fetching rapidly on burst events
      if (debounceRef.current) clearTimeout(debounceRef.current);
      debounceRef.current = setTimeout(() => {
        fetchAnalytics();
      }, 2000);
    });

    return () => {
      unsub();
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [expanded, fetchAnalytics]);

  const handleRefresh = useCallback(() => {
    setRefreshing(true);
    fetchAnalytics();
  }, [fetchAnalytics]);

  const overloadedCount = items.filter((i) => i.is_overloaded).length;
  const idleCount = items.filter((i) => i.is_idle).length;

  const clearFilters = useCallback(() => {
    setSeverityFilter(null);
    setTeamFilter(null);
  }, []);

  const hasActiveFilters = severityFilter !== null || teamFilter !== null;

  return (
    <div className="glass-panel rounded-xl overflow-hidden">
      {/* ── Header ────────────────────────────────────────────────── */}
      <button
        onClick={() => setExpanded(!expanded)}
        className="flex w-full items-center justify-between px-4 py-3 transition-colors hover:bg-soc-700/10"
      >
        <div className="flex items-center gap-2">
          <TrendingUp className="h-4 w-4 text-indigo-400" />
          <h3 className="text-xs font-semibold text-soc-100">Workload Analytics</h3>
          {overloadedCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-red-500/10 px-1.5 py-0.5 text-[10px] text-red-400">
              <Flame className="h-2.5 w-2.5" />
              {overloadedCount} overloaded
            </span>
          )}
          {idleCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-soc-600/30 px-1.5 py-0.5 text-[10px] text-soc-400">
              <Clock className="h-2.5 w-2.5" />
              {idleCount} idle
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {refreshing ? (
            <RefreshCw className="h-3 w-3 animate-spin text-soc-500" />
          ) : (
            <button
              onClick={(e) => {
                e.stopPropagation();
                handleRefresh();
              }}
              className="rounded p-0.5 text-soc-500 hover:text-soc-300 transition-colors"
            >
              <RefreshCw className="h-3 w-3" />
            </button>
          )}
          {expanded ? (
            <ChevronDown className="h-3.5 w-3.5 text-soc-400" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 text-soc-400" />
          )}
        </div>
      </button>

      {/* ── Content ───────────────────────────────────────────────── */}
      {expanded && (
        <div className="px-4 pb-4 space-y-3">
          {loading ? (
            <div className="flex items-center justify-center py-6">
              <div className="h-5 w-5 animate-spin rounded-full border-2 border-soc-600 border-t-indigo-500" />
            </div>
          ) : error ? (
            <div className="flex items-center gap-2 py-4 text-xs text-red-400/80">
              <AlertTriangle className="h-3 w-3" />
              {error}
            </div>
          ) : items.length === 0 ? (
            <div className="py-4 text-center text-xs text-soc-500">
              No analyst data found
            </div>
          ) : (
            <>
              {/* Filters */}
              <div className="flex items-center gap-2 flex-wrap">
                {/* Severity filter */}
                <div className="flex items-center gap-1">
                  <span className="text-[10px] text-soc-500 mr-0.5">Severity:</span>
                  {SEVERITY_OPTIONS.map((opt) => (
                    <button
                      key={opt.value || "all"}
                      onClick={() => setSeverityFilter(opt.value)}
                      className={`rounded px-1.5 py-0.5 text-[10px] font-medium transition-colors ${
                        severityFilter === opt.value
                          ? "bg-indigo-500/20 text-indigo-300"
                          : "text-soc-400 hover:text-soc-200 hover:bg-soc-700/30"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>

                <span className="text-soc-600">|</span>

                {/* Team/Role filter */}
                <div className="flex items-center gap-1">
                  <span className="text-[10px] text-soc-500 mr-0.5">Team:</span>
                  {TEAM_OPTIONS.map((opt) => (
                    <button
                      key={opt.value || "all"}
                      onClick={() => setTeamFilter(opt.value)}
                      className={`rounded px-1.5 py-0.5 text-[10px] font-medium transition-colors ${
                        teamFilter === opt.value
                          ? "bg-indigo-500/20 text-indigo-300"
                          : "text-soc-400 hover:text-soc-200 hover:bg-soc-700/30"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>

                {/* Clear filter button */}
                {hasActiveFilters && (
                  <button
                    onClick={clearFilters}
                    className="flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] text-soc-500 hover:text-soc-300 transition-colors"
                  >
                    <X className="h-2.5 w-2.5" />
                    Clear
                  </button>
                )}
              </div>

              {/* Summary bar */}
              <div className="flex items-center justify-between border-b border-soc-700/30 pb-2">
                <span className="text-[10px] text-soc-500">
                  {items.length} analyst{items.length !== 1 ? "s" : ""}
                  {hasActiveFilters && " (filtered)"}
                </span>
                <span className="text-[10px] text-soc-500">
                  Threshold: {overloadThreshold}
                </span>
              </div>

              {/* ── Heatmap Table ────────────────────────────────── */}
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-soc-700/30">
                      <th className="text-left py-2 pr-2 text-[10px] font-medium text-soc-500">Analyst</th>
                      <th className="text-center py-2 px-1 text-[10px] font-medium text-soc-500">Load</th>
                      <th className="text-center py-2 px-1 text-[10px] font-medium text-red-400/80">Crit</th>
                      <th className="text-center py-2 px-1 text-[10px] font-medium text-orange-400/80">High</th>
                      <th className="text-center py-2 px-1 text-[10px] font-medium text-yellow-400/80">Med</th>
                      <th className="text-center py-2 px-1 text-[10px] font-medium text-emerald-400/80">Low</th>
                      <th className="text-center py-2 px-1 text-[10px] font-medium text-soc-500">SLA Risk</th>
                      <th className="text-right py-2 px-1 text-[10px] font-medium text-soc-500">Avg Resolve</th>
                      <th className="text-center py-2 pl-1 text-[10px] font-medium text-soc-500">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-soc-700/20">
                    {items.map((item) => (
                      <tr
                        key={item.analyst_id}
                        className={`transition-colors ${
                          item.is_overloaded
                            ? "bg-red-500/[0.03]"
                            : item.is_idle
                            ? "bg-soc-700/10"
                            : "hover:bg-soc-700/10"
                        }`}
                      >
                        {/* Analyst */}
                        <td className="py-2 pr-2">
                          <div className="flex items-center gap-2">
                            <div className="flex h-6 w-6 items-center justify-center rounded-full bg-soc-700/50 flex-shrink-0">
                              <User className="h-3 w-3 text-soc-400" />
                            </div>
                            <div className="min-w-0">
                              <div className="flex items-center gap-1">
                                <span className="text-[11px] font-medium text-soc-200 truncate max-w-[120px]">
                                  {item.analyst_name || item.analyst_email.split("@")[0]}
                                </span>
                                <RoleBadge role={item.role} />
                              </div>
                              <div className="text-[9px] text-soc-500 truncate max-w-[140px]">
                                {item.analyst_email}
                              </div>
                            </div>
                          </div>
                        </td>

                        {/* Active load bar */}
                        <td className="py-2 px-1 text-center">
                          <div className="flex items-center justify-center gap-1">
                            <div className="h-1.5 w-10 overflow-hidden rounded-full bg-soc-700">
                              <div
                                className={`h-full rounded-full transition-all ${
                                  item.is_overloaded ? "bg-red-500" : "bg-emerald-500/60"
                                }`}
                                style={{
                                  width: `${Math.min(
                                    (item.total_active / overloadThreshold) * 100,
                                    100
                                  )}%`,
                                }}
                              />
                            </div>
                            <span
                              className={`text-[11px] font-medium tabular-nums ${
                                item.is_overloaded ? "text-red-400" : "text-soc-200"
                              }`}
                            >
                              {item.total_active}
                            </span>
                          </div>
                        </td>

                        {/* Severity heatmap cells */}
                        <td className="py-2 px-1 text-center">
                          <HeatCell
                            count={item.severity_counts.critical}
                            severity="critical"
                          />
                        </td>
                        <td className="py-2 px-1 text-center">
                          <HeatCell
                            count={item.severity_counts.high}
                            severity="high"
                          />
                        </td>
                        <td className="py-2 px-1 text-center">
                          <HeatCell
                            count={item.severity_counts.medium}
                            severity="medium"
                          />
                        </td>
                        <td className="py-2 px-1 text-center">
                          <HeatCell
                            count={item.severity_counts.low}
                            severity="low"
                          />
                        </td>

                        {/* SLA Risk */}
                        <td className="py-2 px-1 text-center">
                          <SLAIndicator
                            within={item.active_within_sla}
                            atRisk={item.active_sla_at_risk}
                            breached={item.active_sla_breached}
                          />
                        </td>

                        {/* Avg resolution */}
                        <td className="py-2 px-1 text-right">
                          {item.avg_resolution_hours !== null ? (
                            <span className="text-[11px] text-soc-300 tabular-nums">
                              {item.avg_resolution_hours.toFixed(1)}h
                            </span>
                          ) : (
                            <span className="text-[10px] text-soc-600">—</span>
                          )}
                          {item.resolved_count > 0 && (
                            <span className="text-[9px] text-soc-600 ml-1">
                              ({item.resolved_count})
                            </span>
                          )}
                        </td>

                        {/* Risk badge */}
                        <td className="py-2 pl-1 text-center">
                          <RiskBadge level={item.risk_level} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Legend */}
              <div className="flex items-center gap-4 pt-1 border-t border-soc-700/20">
                <span className="text-[9px] text-soc-500">Heatmap: incident count by severity</span>
                <div className="flex items-center gap-2">
                  <span className="flex items-center gap-1 text-[9px] text-soc-500">
                    <span className="inline-block h-2 w-2 rounded-sm bg-green-500/50" /> SLA OK
                  </span>
                  <span className="flex items-center gap-1 text-[9px] text-soc-500">
                    <span className="inline-block h-2 w-2 rounded-sm bg-amber-500/50" /> At Risk
                  </span>
                  <span className="flex items-center gap-1 text-[9px] text-soc-500">
                    <span className="inline-block h-2 w-2 rounded-sm bg-red-500/50" /> Breached
                  </span>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

export default WorkloadHeatmap;
