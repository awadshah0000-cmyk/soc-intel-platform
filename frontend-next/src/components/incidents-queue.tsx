"use client";

import { useState, useEffect, useCallback } from "react";
import {
  Search,
  ArrowUpDown,
  AlertTriangle,
  ChevronDown,
  ExternalLink,
} from "lucide-react";
import type { IncidentQueueItem, Severity, IncidentStatus } from "@/types";
import { getIncidents } from "@/lib/api";

const SEVERITY_COLORS: Record<Severity, string> = {
  critical: "bg-severity-critical",
  high: "bg-severity-high",
  medium: "bg-severity-medium",
  low: "bg-severity-low",
};

const STATUS_COLORS: Record<string, string> = {
  open: "bg-status-open text-blue-100",
  under_investigation: "bg-status-investigating text-purple-100",
  escalated: "bg-status-escalated text-red-100",
  closed: "bg-status-closed text-green-100",
};

const STATUS_LABELS: Record<string, string> = {
  open: "Open",
  under_investigation: "Investigating",
  escalated: "Escalated",
  closed: "Closed",
};

export default function IncidentsQueue() {
  const [incidents, setIncidents] = useState<IncidentQueueItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [severityFilter, setSeverityFilter] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [sortBy, setSortBy] = useState("created_at");
  const [sortDir, setSortDir] = useState("desc");
  const [page, setPage] = useState(0);
  const pageSize = 10;

  const fetchIncidents = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getIncidents({
        status: statusFilter || undefined,
        severity: severityFilter || undefined,
        search: search || undefined,
        sort_by: sortBy,
        sort_dir: sortDir,
        limit: pageSize,
        offset: page * pageSize,
      });
      setIncidents(data.items);
      setTotal(data.total);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load incidents");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, severityFilter, search, sortBy, sortDir, page]);

  useEffect(() => {
    fetchIncidents();
  }, [fetchIncidents]);

  const toggleSort = (field: string) => {
    if (sortBy === field) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(field);
      setSortDir("desc");
    }
  };

  const totalPages = Math.ceil(total / pageSize);

  return (
    <div className="glass-panel rounded-xl">
      {/* Header */}
      <div className="border-b border-soc-700/50 px-5 py-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-5 w-5 text-amber-400" />
            <h2 className="text-sm font-semibold text-soc-100">
              Incidents Queue
            </h2>
            <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs font-medium text-soc-300">
              {total}
            </span>
          </div>
          <button
            onClick={fetchIncidents}
            className="rounded-lg border border-soc-700/50 px-3 py-1.5 text-xs text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200"
          >
            Refresh
          </button>
        </div>

        {/* Filters row */}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {/* Search */}
          <div className="relative flex-1 min-w-[160px] max-w-xs">
            <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-soc-500" />
            <input
              type="text"
              placeholder="Search incidents..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(0);
              }}
              className="w-full rounded-lg border border-soc-700/50 bg-soc-800/60 py-1.5 pl-8 pr-3 text-xs text-soc-200 placeholder-soc-500 outline-none transition-colors focus:border-blue-500/50 focus:ring-1 focus:ring-blue-500/20"
            />
          </div>

          {/* Status filter */}
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(0);
            }}
            className="rounded-lg border border-soc-700/50 bg-soc-800/60 px-2.5 py-1.5 text-xs text-soc-300 outline-none transition-colors focus:border-blue-500/50"
          >
            <option value="">All Statuses</option>
            <option value="open">Open</option>
            <option value="under_investigation">Investigating</option>
            <option value="escalated">Escalated</option>
            <option value="closed">Closed</option>
          </select>

          {/* Severity filter */}
          <select
            value={severityFilter}
            onChange={(e) => {
              setSeverityFilter(e.target.value);
              setPage(0);
            }}
            className="rounded-lg border border-soc-700/50 bg-soc-800/60 px-2.5 py-1.5 text-xs text-soc-300 outline-none transition-colors focus:border-blue-500/50"
          >
            <option value="">All Severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        {loading ? (
          <div className="flex items-center justify-center py-16">
            <div className="h-6 w-6 animate-spin rounded-full border-2 border-soc-600 border-t-blue-500" />
          </div>
        ) : error ? (
          <div className="flex flex-col items-center justify-center py-16 text-center">
            <AlertTriangle className="mb-2 h-8 w-8 text-red-500/60" />
            <p className="text-sm text-red-400/80">{error}</p>
            <button
              onClick={fetchIncidents}
              className="mt-2 text-xs text-blue-400 hover:text-blue-300"
            >
              Retry
            </button>
          </div>
        ) : incidents.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-16 text-center">
            <AlertTriangle className="mb-2 h-8 w-8 text-soc-600" />
            <p className="text-sm text-soc-500">No incidents match your filters</p>
            <button
              onClick={() => {
                setSearch("");
                setStatusFilter("");
                setSeverityFilter("");
              }}
              className="mt-2 text-xs text-blue-400 hover:text-blue-300"
            >
              Clear filters
            </button>
          </div>
        ) : (
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-soc-700/50 text-xs text-soc-400">
                <th className="px-5 py-3 font-medium">Severity</th>
                <th className="px-2 py-3 font-medium">Title</th>
                <th className="px-2 py-3 font-medium">Status</th>
                <th className="px-2 py-3 font-medium">
                  <button
                    onClick={() => toggleSort("alert_count")}
                    className="flex items-center gap-1 transition-colors hover:text-soc-200"
                  >
                    Alerts
                    <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="px-2 py-3 font-medium">
                  <button
                    onClick={() => toggleSort("confidence_score")}
                    className="flex items-center gap-1 transition-colors hover:text-soc-200"
                  >
                    Score
                    <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="px-2 py-3 font-medium">
                  <button
                    onClick={() => toggleSort("created_at")}
                    className="flex items-center gap-1 transition-colors hover:text-soc-200"
                  >
                    Created
                    <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="px-5 py-3 font-medium">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-soc-700/30">
              {incidents.map((inc) => (
                <tr
                  key={inc.id}
                  className="transition-colors hover:bg-soc-700/20"
                >
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-2">
                      <span
                        className={`inline-block h-2 w-2 rounded-full ${
                          SEVERITY_COLORS[inc.severity as Severity] ||
                          "bg-soc-500"
                        }`}
                      />
                      <span className="text-xs font-medium capitalize text-soc-300">
                        {inc.severity}
                      </span>
                    </div>
                  </td>
                  <td className="max-w-xs truncate px-2 py-3 text-sm font-medium text-soc-100">
                    {inc.title}
                  </td>
                  <td className="px-2 py-3">
                    <span
                      className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        STATUS_COLORS[inc.status] || "bg-soc-700 text-soc-400"
                      }`}
                    >
                      {STATUS_LABELS[inc.status] || inc.status}
                    </span>
                  </td>
                  <td className="px-2 py-3 text-xs text-soc-400">
                    {inc.alert_count}
                  </td>
                  <td className="px-2 py-3">
                    <div className="flex items-center gap-2">
                      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-soc-700">
                        <div
                          className={`h-full rounded-full transition-all ${
                            inc.confidence_score >= 80
                              ? "bg-severity-critical"
                              : inc.confidence_score >= 55
                              ? "bg-severity-high"
                              : inc.confidence_score >= 25
                              ? "bg-severity-medium"
                              : "bg-severity-low"
                          }`}
                          style={{ width: `${inc.confidence_score}%` }}
                        />
                      </div>
                      <span className="text-xs text-soc-400">
                        {inc.confidence_score.toFixed(0)}%
                      </span>
                    </div>
                  </td>
                  <td className="px-2 py-3 text-xs text-soc-500">
                    {inc.created_at
                      ? new Date(inc.created_at).toLocaleDateString("en-US", {
                          month: "short",
                          day: "numeric",
                          hour: "2-digit",
                          minute: "2-digit",
                        })
                      : "—"}
                  </td>
                  <td className="px-5 py-3">
                    <button className="rounded-lg border border-soc-700/50 p-1.5 text-soc-500 transition-colors hover:border-soc-600 hover:text-soc-300">
                      <ExternalLink className="h-3.5 w-3.5" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between border-t border-soc-700/50 px-5 py-3">
          <span className="text-xs text-soc-500">
            Page {page + 1} of {totalPages} ({total} total)
          </span>
          <div className="flex items-center gap-1">
            <button
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              disabled={page === 0}
              className="rounded-lg border border-soc-700/50 px-3 py-1.5 text-xs text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200 disabled:cursor-not-allowed disabled:opacity-40"
            >
              Previous
            </button>
            {Array.from({ length: Math.min(totalPages, 5) }, (_, i) => {
              const start = Math.max(
                0,
                Math.min(page - 2, totalPages - 5),
              );
              const idx = start + i;
              if (idx >= totalPages) return null;
              return (
                <button
                  key={idx}
                  onClick={() => setPage(idx)}
                  className={`rounded-lg border px-3 py-1.5 text-xs transition-colors ${
                    idx === page
                      ? "border-blue-500/50 bg-blue-500/10 text-blue-400"
                      : "border-soc-700/50 text-soc-400 hover:border-soc-600 hover:text-soc-200"
                  }`}
                >
                  {idx + 1}
                </button>
              );
            })}
            <button
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              disabled={page >= totalPages - 1}
              className="rounded-lg border border-soc-700/50 px-3 py-1.5 text-xs text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200 disabled:cursor-not-allowed disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
