"use client";

import { useState, useEffect, useCallback, useMemo, useRef } from "react";
import {
  ArrowUpDown,
  ArrowUp,
  ArrowDown,
  Search,
  AlertTriangle,
  RefreshCw,
  TrendingUp,
  Clock,
  Flame,
  Activity,
  User,
  ChevronDown,
  ChevronRight,
  X,
} from "lucide-react";
import type { AnalystAnalyticsItem } from "@/types";
import { getWorkloadAnalytics } from "@/lib/api";
import { alertWs } from "@/lib/websocket";

// ── Sort configuration ──────────────────────────────────────────────

type SortKey = "total_active" | "avg_resolution_hours" | "resolved_count" | "active_sla_at_risk" | "active_sla_breached" | "analyst_name" | "open_count" | "investigating_count";
type SortDir = "asc" | "desc";

interface SortConfig {
  key: SortKey;
  dir: SortDir;
}

// ── Risk level chip styles ──────────────────────────────────────────

const RISK_STYLES: Record<string, string> = {
  overloaded: "bg-red-500/15 text-red-400 border-red-500/25",
  normal: "bg-emerald-500/10 text-emerald-400 border-emerald-500/15",
  idle: "bg-soc-600/20 text-soc-400 border-soc-500/20",
};

const RISK_ICONS: Record<string, React.ReactNode> = {
  overloaded: <Flame className="h-2.5 w-2.5" />,
  idle: <Clock className="h-2.5 w-2.5" />,
  normal: <Activity className="h-2.5 w-2.5" />,
};

// ── SLA bar sub-component ─────────────────────────────────────────────

function SLABar({ within, atRisk, breached }: { within: number; atRisk: number; breached: number }) {
  const total = within + atRisk + breached;
  if (total === 0) return <span className="text-[10px] text-soc-600">—</span>;
  return (
    <div className="flex items-center gap-1.5 justify-end">
      <div className="flex h-1.5 w-12 overflow-hidden rounded-full bg-soc-700">
        {within > 0 && <div className="bg-emerald-500/60" style={{ width: `${(within / total) * 100}%` }} />}
        {atRisk > 0 && <div className="bg-amber-500/60" style={{ width: `${(atRisk / total) * 100}%` }} />}
        {breached > 0 && <div className="bg-red-500/60" style={{ width: `${(breached / total) * 100}%` }} />}
      </div>
      <span className="text-[10px] text-soc-500 tabular-nums min-w-[3ch] text-right">
        {breached > 0 && <span className="text-red-400">{breached}</span>}
        {breached > 0 && atRisk > 0 && <span className="text-soc-600">/</span>}
        {atRisk > 0 && <span className="text-amber-400">{atRisk}</span>}
      </span>
    </div>
  );
}

// ── Sortable header ──────────────────────────────────────────────────

function SortHeader({
  label,
  sortKey,
  currentSort,
  onSort,
  className = "",
}: {
  label: string;
  sortKey: SortKey;
  currentSort: SortConfig;
  onSort: (key: SortKey) => void;
  className?: string;
}) {
  const isActive = currentSort.key === sortKey;
  return (
    <button
      onClick={() => onSort(sortKey)}
      className={`inline-flex items-center gap-1 text-[10px] font-medium transition-colors hover:text-soc-200 ${
        isActive ? "text-indigo-400" : "text-soc-500"
      } ${className}`}
    >
      {label}
      {isActive ? (
        currentSort.dir === "desc" ? (
          <ArrowDown className="h-2.5 w-2.5" />
        ) : (
          <ArrowUp className="h-2.5 w-2.5" />
        )
      ) : (
        <ArrowUpDown className="h-2.5 w-2.5 opacity-40" />
      )}
    </button>
  );
}

// ── Risk badge ───────────────────────────────────────────────────────

function RiskBadge({ level }: { level: string }) {
  const style = RISK_STYLES[level] || RISK_STYLES.normal;
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 text-[10px] font-medium ${style}`}>
      {RISK_ICONS[level] || null}
      {level}
    </span>
  );
}

// ── Role badge ───────────────────────────────────────────────────────

function RoleBadge({ role }: { role: string }) {
  const colors: Record<string, string> = {
    admin: "border-purple-500/30 bg-purple-500/10 text-purple-400",
    manager: "border-blue-500/30 bg-blue-500/10 text-blue-400",
    analyst: "border-cyan-500/30 bg-cyan-500/10 text-cyan-400",
  };
  return (
    <span className={`inline-flex items-center rounded-full border px-1.5 py-0.5 text-[9px] font-medium ${colors[role] || "border-soc-600 text-soc-400"}`}>
      {role}
    </span>
  );
}

// ── Workload bar ─────────────────────────────────────────────────────

function WorkloadMiniBar({ current, max }: { current: number; max: number }) {
  const pct = Math.min((current / max) * 100, 100);
  const color = pct >= 100 ? "bg-red-500" : pct >= 75 ? "bg-amber-500" : pct >= 50 ? "bg-yellow-500" : "bg-emerald-500";
  return (
    <div className="flex items-center gap-2 justify-end">
      <div className="h-1.5 w-12 overflow-hidden rounded-full bg-soc-700">
        <div className={`h-full rounded-full transition-all duration-500 ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span className={`text-[11px] font-medium tabular-nums ${current >= max ? "text-red-400" : "text-soc-200"}`}>
        {current}
      </span>
    </div>
  );
}

// ── Main component ───────────────────────────────────────────────────

const REFRESH_EVENTS = [
  "incident.updated",
  "incident.status_changed",
  "incident.assigned",
  "incident.reassigned",
  "incident.claimed",
  "incident.created",
  "sla.breach.created",
];

export function AnalystComparisonTable() {
  const [items, setItems] = useState<AnalystAnalyticsItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [sort, setSort] = useState<SortConfig>({ key: "total_active", dir: "desc" });
  const [searchQuery, setSearchQuery] = useState("");
  const [overloadThreshold, setOverloadThreshold] = useState(10);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const fetchData = useCallback(async () => {
    setError(null);
    try {
      const data = await getWorkloadAnalytics();
      setItems(data.items);
      setOverloadThreshold(data.overload_threshold);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analyst data");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  // ── WebSocket real-time updates ─────────────────────────────────
  useEffect(() => {
    if (!expanded) return;
    const unsub = alertWs.subscribe((event) => {
      if (!REFRESH_EVENTS.includes(event.event)) return;
      if (debounceRef.current) clearTimeout(debounceRef.current);
      debounceRef.current = setTimeout(() => fetchData(), 2000);
    });
    return () => {
      unsub();
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [expanded, fetchData]);

  const handleSort = useCallback((key: SortKey) => {
    setSort((prev) => ({
      key,
      dir: prev.key === key && prev.dir === "desc" ? "asc" : "desc",
    }));
  }, []);

  const handleRefresh = useCallback(() => {
    setRefreshing(true);
    fetchData();
  }, [fetchData]);

  // ── Sort + filter ───────────────────────────────────────────────
  const sorted = useMemo(() => {
    let filtered = items;
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      filtered = items.filter(
        (i) =>
          (i.analyst_name || "").toLowerCase().includes(q) ||
          i.analyst_email.toLowerCase().includes(q) ||
          i.role.toLowerCase().includes(q)
      );
    }

    return [...filtered].sort((a, b) => {
      let cmp = 0;
      switch (sort.key) {
        case "analyst_name":
          cmp = (a.analyst_name || a.analyst_email).localeCompare(b.analyst_name || b.analyst_email);
          break;
        case "total_active":
          cmp = a.total_active - b.total_active;
          break;
        case "open_count":
          cmp = a.open_count - b.open_count;
          break;
        case "investigating_count":
          cmp = a.investigating_count - b.investigating_count;
          break;
        case "avg_resolution_hours":
          cmp = (a.avg_resolution_hours ?? 999) - (b.avg_resolution_hours ?? 999);
          break;
        case "resolved_count":
          cmp = a.resolved_count - b.resolved_count;
          break;
        case "active_sla_at_risk":
          cmp = a.active_sla_at_risk - b.active_sla_at_risk;
          break;
        case "active_sla_breached":
          cmp = a.active_sla_breached - b.active_sla_breached;
          break;
      }
      return sort.dir === "desc" ? -cmp : cmp;
    });
  }, [items, sort, searchQuery]);

  const overloadedCount = items.filter((i) => i.is_overloaded).length;
  const idleCount = items.filter((i) => i.is_idle).length;

  return (
    <div className="glass-panel rounded-xl overflow-hidden">
      {/* ── Header ────────────────────────────────────────────────── */}
      <button
        onClick={() => setExpanded(!expanded)}
        className="flex w-full items-center justify-between px-4 py-3 transition-colors hover:bg-soc-700/10"
      >
        <div className="flex items-center gap-2">
          <TrendingUp className="h-4 w-4 text-emerald-400" />
          <h3 className="text-xs font-semibold text-soc-100">Analyst Comparison</h3>
          {overloadedCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-red-500/10 px-1.5 py-0.5 text-[10px] text-red-400">
              <Flame className="h-2.5 w-2.5" />
              {overloadedCount}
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
              <div className="h-5 w-5 animate-spin rounded-full border-2 border-soc-600 border-t-emerald-500" />
            </div>
          ) : error ? (
            <div className="flex items-center gap-2 py-4 text-xs text-red-400/80">
              <AlertTriangle className="h-3 w-3" />
              {error}
            </div>
          ) : items.length === 0 ? (
            <div className="py-4 text-center text-xs text-soc-500">No analyst data found</div>
          ) : (
            <>
              {/* Search bar + Summary */}
              <div className="flex items-center justify-between gap-3">
                <div className="relative flex-1 max-w-xs">
                  <Search className="absolute left-2 top-1/2 h-3 w-3 -translate-y-1/2 text-soc-500" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search analysts..."
                    className="w-full rounded-lg border border-soc-700/50 bg-soc-800/60 py-1.5 pl-7 pr-2 text-[11px] text-soc-200 placeholder:text-soc-500 focus:border-indigo-500/40 focus:outline-none focus:ring-1 focus:ring-indigo-500/20 transition-colors"
                  />
                  {searchQuery && (
                    <button
                      onClick={() => setSearchQuery("")}
                      className="absolute right-2 top-1/2 -translate-y-1/2 text-soc-500 hover:text-soc-300"
                    >
                      <X className="h-2.5 w-2.5" />
                    </button>
                  )}
                </div>
                <span className="text-[10px] text-soc-500">
                  {sorted.length} of {items.length} analysts
                </span>
              </div>

              {/* ── Comparison Table ──────────────────────────────── */}
              <div className="overflow-x-auto -mx-4 px-4">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-soc-700/30">
                      <th className="text-left py-2 pr-3">
                        <SortHeader label="Analyst" sortKey="analyst_name" currentSort={sort} onSort={handleSort} />
                      </th>
                      <th className="text-right py-2 px-2">
                        <SortHeader label="Active" sortKey="total_active" currentSort={sort} onSort={handleSort} />
                      </th>
                      <th className="text-right py-2 px-2">
                        <SortHeader label="Open" sortKey="open_count" currentSort={sort} onSort={handleSort} />
                      </th>
                      <th className="text-right py-2 px-2">
                        <SortHeader label="Invest." sortKey="investigating_count" currentSort={sort} onSort={handleSort} />
                      </th>
                      <th className="text-right py-2 px-2">
                        <SortHeader label="Avg Resolve" sortKey="avg_resolution_hours" currentSort={sort} onSort={handleSort} />
                      </th>
                      <th className="text-right py-2 px-2">
                        <SortHeader label="Resolved" sortKey="resolved_count" currentSort={sort} onSort={handleSort} />
                      </th>
                      <th className="text-right py-2 px-2">
                        <SortHeader label="SLA Risk" sortKey="active_sla_at_risk" currentSort={sort} onSort={handleSort} />
                      </th>
                      <th className="text-right py-2 px-2">
                        <SortHeader label="Breached" sortKey="active_sla_breached" currentSort={sort} onSort={handleSort} />
                      </th>
                      <th className="text-center py-2 pl-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-soc-700/20">
                    {sorted.map((item) => (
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
                        {/* Analyst name */}
                        <td className="py-2 pr-3">
                          <div className="flex items-center gap-2">
                            <div className="flex h-6 w-6 items-center justify-center rounded-full bg-soc-700/50 flex-shrink-0">
                              <User className="h-3 w-3 text-soc-400" />
                            </div>
                            <div className="min-w-0">
                              <div className="flex items-center gap-1">
                                <span className="text-[11px] font-medium text-soc-200 truncate max-w-[100px]">
                                  {item.analyst_name || item.analyst_email.split("@")[0]}
                                </span>
                                <RoleBadge role={item.role} />
                              </div>
                            </div>
                          </div>
                        </td>

                        {/* Active workload */}
                        <td className="py-2 px-2 text-right">
                          <WorkloadMiniBar current={item.total_active} max={overloadThreshold} />
                        </td>

                        {/* Open count */}
                        <td className="py-2 px-2 text-right">
                          <span className="text-[11px] tabular-nums text-soc-300">{item.open_count}</span>
                        </td>

                        {/* Investigating count */}
                        <td className="py-2 px-2 text-right">
                          <span className="text-[11px] tabular-nums text-soc-300">{item.investigating_count}</span>
                        </td>

                        {/* Avg resolution */}
                        <td className="py-2 px-2 text-right">
                          {item.avg_resolution_hours !== null ? (
                            <span className="text-[11px] tabular-nums text-soc-300">
                              {item.avg_resolution_hours.toFixed(1)}h
                            </span>
                          ) : (
                            <span className="text-[10px] text-soc-600">—</span>
                          )}
                        </td>

                        {/* Resolved count */}
                        <td className="py-2 px-2 text-right">
                          <span className="text-[11px] tabular-nums text-soc-300">{item.resolved_count}</span>
                        </td>

                        {/* SLA at risk */}
                        <td className="py-2 px-2 text-right">
                          <SLABar
                            within={item.active_within_sla}
                            atRisk={item.active_sla_at_risk}
                            breached={item.active_sla_breached}
                          />
                        </td>

                        {/* SLA breached */}
                        <td className="py-2 px-2 text-right">
                          <span className={`text-[11px] tabular-nums ${item.active_sla_breached > 0 ? "text-red-400 font-medium" : "text-soc-500"}`}>
                            {item.active_sla_breached}
                          </span>
                        </td>

                        {/* Risk status */}
                        <td className="py-2 pl-2 text-center">
                          <RiskBadge level={item.risk_level} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Legend + threshold info */}
              <div className="flex items-center justify-between pt-1 border-t border-soc-700/20">
                <div className="flex items-center gap-3">
                  <span className="text-[9px] text-soc-500">
                    Sort by clicking column headers · Search by name, email, or role
                  </span>
                  <div className="flex items-center gap-2">
                    <span className="flex items-center gap-1 text-[9px] text-soc-500">
                      <span className="inline-block h-2 w-2 rounded-sm bg-green-500/50" /> OK
                    </span>
                    <span className="flex items-center gap-1 text-[9px] text-soc-500">
                      <span className="inline-block h-2 w-2 rounded-sm bg-amber-500/50" /> Risk
                    </span>
                    <span className="flex items-center gap-1 text-[9px] text-soc-500">
                      <span className="inline-block h-2 w-2 rounded-sm bg-red-500/50" /> Breach
                    </span>
                  </div>
                </div>
                <span className="text-[9px] text-soc-600">Threshold: {overloadThreshold}</span>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

export default AnalystComparisonTable;
