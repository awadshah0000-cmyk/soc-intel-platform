"use client";

import { useState, useEffect, useCallback } from "react";
import {
  Users,
  AlertTriangle,
  RefreshCw,
  User,
  Shield,
  ChevronDown,
  ChevronRight,
  Activity,
} from "lucide-react";
import type { AnalystWorkloadItem } from "@/types";
import { getWorkload } from "@/lib/api";

function WorkloadBar({ current, max }: { current: number; max: number }) {
  const pct = Math.min((current / max) * 100, 100);
  const color =
    pct >= 100
      ? "bg-red-500"
      : pct >= 75
      ? "bg-amber-500"
      : pct >= 50
      ? "bg-yellow-500"
      : "bg-emerald-500";

  return (
    <div className="flex items-center gap-2 flex-1">
      <div className="h-2 flex-1 overflow-hidden rounded-full bg-soc-700">
        <div
          className={`h-full rounded-full transition-all duration-500 ${color}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="text-[10px] font-medium text-soc-400 min-w-[3ch] text-right tabular-nums">
        {current}
      </span>
    </div>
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

export function WorkloadDashboard() {
  const [workloads, setWorkloads] = useState<AnalystWorkloadItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [maxWorkload, setMaxWorkload] = useState(10);
  const [refreshing, setRefreshing] = useState(false);

  const fetchWorkloads = useCallback(async () => {
    setError(null);
    try {
      const data = await getWorkload();
      setWorkloads(data.items);
      setMaxWorkload(data.max_workload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workloads");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    fetchWorkloads();
  }, [fetchWorkloads]);

  const handleRefresh = useCallback(() => {
    setRefreshing(true);
    fetchWorkloads();
  }, [fetchWorkloads]);

  const overloadedCount = workloads.filter((w) => w.is_overloaded).length;

  return (
    <div className="glass-panel rounded-xl overflow-hidden">
      {/* ── Header ────────────────────────────────────────────────── */}
      <button
        onClick={() => setExpanded(!expanded)}
        className="flex w-full items-center justify-between px-4 py-3 transition-colors hover:bg-soc-700/10"
      >
        <div className="flex items-center gap-2">
          <Users className="h-4 w-4 text-blue-400" />
          <h3 className="text-xs font-semibold text-soc-100">Analyst Workload</h3>
          {overloadedCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-red-500/10 px-1.5 py-0.5 text-[10px] text-red-400">
              <AlertTriangle className="h-2.5 w-2.5" />
              {overloadedCount} overloaded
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
        <div className="px-4 pb-4 space-y-2">
          {loading ? (
            <div className="flex items-center justify-center py-6">
              <div className="h-5 w-5 animate-spin rounded-full border-2 border-soc-600 border-t-blue-500" />
            </div>
          ) : error ? (
            <div className="flex items-center gap-2 py-4 text-xs text-red-400/80">
              <AlertTriangle className="h-3 w-3" />
              {error}
            </div>
          ) : workloads.length === 0 ? (
            <div className="py-4 text-center text-xs text-soc-500">
              No analysts found
            </div>
          ) : (
            <>
              {/* Summary row */}
              <div className="flex items-center justify-between border-b border-soc-700/30 pb-2 mb-1">
                <span className="text-[10px] text-soc-500">
                  {workloads.length} analyst{workloads.length !== 1 ? "s" : ""}
                </span>
                <span className="text-[10px] text-soc-500">
                  Max workload: {maxWorkload}
                </span>
              </div>

              {/* Workload list */}
              {workloads.map((w) => (
                <div
                  key={w.analyst_id}
                  className={`flex items-center gap-3 rounded-lg px-3 py-2 transition-colors ${
                    w.is_overloaded
                      ? "bg-red-500/5 border border-red-500/20"
                      : "hover:bg-soc-700/20"
                  }`}
                >
                  <div className="flex h-7 w-7 items-center justify-center rounded-full bg-soc-700/50 flex-shrink-0">
                    <User className="h-3.5 w-3.5 text-soc-400" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="text-xs font-medium text-soc-200 truncate">
                        {w.analyst_name || w.analyst_email.split("@")[0]}
                      </span>
                      <RoleBadge role={w.role} />
                    </div>
                    <div className="flex items-center gap-2 mt-1">
                      <WorkloadBar current={w.total_active} max={maxWorkload} />
                    </div>
                  </div>
                </div>
              ))}
            </>
          )}
        </div>
      )}
    </div>
  );
}

export default WorkloadDashboard;
