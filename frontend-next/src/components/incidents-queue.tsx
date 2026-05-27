"use client";

import { useState, useEffect, useCallback } from "react";
import {
  Search,
  ArrowUpDown,
  AlertTriangle,
  ChevronDown,
  ExternalLink,
  Shield,
  Eye,
  CircleOff,
} from "lucide-react";
import type { IncidentQueueItem, Severity, IncidentStatus } from "@/types";
import { getIncidents, recordAction } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface IncidentsQueueProps {
  onInvestigate?: (incidentId: string) => void;
  onSelectIncident?: (incidentId: string | null) => void;
}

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

interface ActionModalState {
  isOpen: boolean;
  incidentId: string | null;
  incidentTitle: string;
  action: "escalate" | "investigate" | "dismiss" | null;
  reason: string;
  submitting: boolean;
  error: string | null;
}

const ACTION_LABELS: Record<string, { label: string }> = {
  escalate: { label: "Escalate Incident" },
  investigate: { label: "Mark Investigating" },
  dismiss: { label: "Dismiss Incident" },
};

export default function IncidentsQueue({ onInvestigate, onSelectIncident }: IncidentsQueueProps = {}) {
  const { user } = useAuth();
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

  const [actionModal, setActionModal] = useState<ActionModalState>({
    isOpen: false,
    incidentId: null,
    incidentTitle: "",
    action: null,
    reason: "",
    submitting: false,
    error: null,
  });

  const openActionModal = useCallback(
    (incidentId: string, incidentTitle: string, action: "escalate" | "investigate" | "dismiss") => {
      setActionModal({
        isOpen: true,
        incidentId,
        incidentTitle,
        action,
        reason: "",
        submitting: false,
        error: null,
      });
    },
    [],
  );

  const closeActionModal = useCallback(() => {
    setActionModal((prev) => ({ ...prev, isOpen: false }));
  }, []);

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

  const submitAction = useCallback(async () => {
    if (!actionModal.incidentId || !actionModal.action || !user) return;

    setActionModal((prev) => ({ ...prev, submitting: true, error: null }));

    try {
      await recordAction(
        actionModal.incidentId,
        actionModal.action,
        user.id,
        actionModal.reason || undefined,
      );
      // Refresh the incident list after a successful action
      closeActionModal();
      fetchIncidents();
    } catch (err) {
      setActionModal((prev) => ({
        ...prev,
        submitting: false,
        error: err instanceof Error ? err.message : "Failed to record action",
      }));
    }
  }, [actionModal.incidentId, actionModal.action, actionModal.reason, user, closeActionModal, fetchIncidents]);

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
                  onClick={() => onSelectIncident?.(inc.id)}
                  className="cursor-pointer transition-colors hover:bg-soc-700/20"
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
                  <td className="px-2 py-3">
                    <div className="flex items-center gap-1.5">
                      {/* Escalate */}
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          openActionModal(inc.id, inc.title, "escalate");
                        }}
                        className="rounded-md border border-red-500/20 bg-red-500/5 px-2 py-1 text-[11px] font-medium text-red-400 transition-colors hover:bg-red-500/15 hover:border-red-500/40"
                        title="Escalate Incident"
                      >
                        Escalate
                      </button>
                      {/* Investigate */}
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          openActionModal(inc.id, inc.title, "investigate");
                        }}
                        className="rounded-md border border-purple-500/20 bg-purple-500/5 px-2 py-1 text-[11px] font-medium text-purple-400 transition-colors hover:bg-purple-500/15 hover:border-purple-500/40"
                        title="Mark Investigating"
                      >
                        Investigate
                      </button>
                      {/* Dismiss */}
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          openActionModal(inc.id, inc.title, "dismiss");
                        }}
                        className="rounded-md border border-green-500/20 bg-green-500/5 px-2 py-1 text-[11px] font-medium text-green-400 transition-colors hover:bg-green-500/15 hover:border-green-500/40"
                        title="Dismiss Incident"
                      >
                        Dismiss
                      </button>
                      {/* Investigate detail link */}
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          onInvestigate?.(inc.id);
                        }}
                        className="rounded-lg border border-soc-700/50 p-1.5 text-soc-500 transition-colors hover:border-soc-600 hover:text-soc-300"
                        title="Open investigation detail"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                      </button>
                    </div>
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

      {/* ── Action Confirmation Modal ───────────────────────────────── */}
      {actionModal.isOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center">
          {/* Backdrop */}
          <div
            className="absolute inset-0 bg-black/60 backdrop-blur-sm"
            onClick={closeActionModal}
          />

          {/* Modal panel */}
          <div className="relative w-full max-w-md rounded-xl border border-soc-700/50 bg-soc-800 shadow-2xl shadow-black/40">
            {/* Header */}
            <div className="border-b border-soc-700/50 px-5 py-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  {actionModal.action === "escalate" && (
                    <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-red-500/15">
                      <Shield className="h-4 w-4 text-red-400" />
                    </div>
                  )}
                  {actionModal.action === "investigate" && (
                    <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-purple-500/15">
                      <Eye className="h-4 w-4 text-purple-400" />
                    </div>
                  )}
                  {actionModal.action === "dismiss" && (
                    <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-green-500/15">
                      <CircleOff className="h-4 w-4 text-green-400" />
                    </div>
                  )}
                  <div>
                    <h3 className="text-sm font-semibold text-soc-100">
                      {actionModal.action
                        ? ACTION_LABELS[actionModal.action]?.label || "Confirm Action"
                        : "Confirm Action"}
                    </h3>
                    <p className="mt-0.5 text-xs text-soc-500">
                      {actionModal.incidentTitle}
                    </p>
                  </div>
                </div>
              </div>
            </div>

            {/* Body */}
            <div className="px-5 py-4">
              <label
                htmlFor="action-reason"
                className="mb-1.5 block text-xs font-medium text-soc-300"
              >
                Analyst Reason
                <span className="ml-1 text-soc-500">(optional)</span>
              </label>
              <textarea
                id="action-reason"
                value={actionModal.reason}
                onChange={(e) =>
                  setActionModal((prev) => ({ ...prev, reason: e.target.value }))
                }
                placeholder="Why are you taking this action?"
                rows={3}
                className="w-full resize-none rounded-lg border border-soc-700/50 bg-soc-900/60 px-3 py-2 text-xs text-soc-200 placeholder-soc-500 outline-none transition-colors focus:border-blue-500/50 focus:ring-1 focus:ring-blue-500/20"
              />

              {actionModal.error && (
                <div className="mt-3 flex items-center gap-2 rounded-lg border border-red-500/20 bg-red-500/5 px-3 py-2">
                  <AlertTriangle className="h-3.5 w-3.5 flex-shrink-0 text-red-400" />
                  <p className="text-xs text-red-300">{actionModal.error}</p>
                </div>
              )}
            </div>

            {/* Footer */}
            <div className="flex items-center justify-end gap-2 border-t border-soc-700/50 px-5 py-3">
              <button
                onClick={closeActionModal}
                disabled={actionModal.submitting}
                className="rounded-lg border border-soc-700/50 px-4 py-2 text-xs font-medium text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200 disabled:cursor-not-allowed disabled:opacity-40"
              >
                Cancel
              </button>
              <button
                onClick={submitAction}
                disabled={actionModal.submitting}
                className={`rounded-lg px-4 py-2 text-xs font-medium text-white transition-all disabled:cursor-not-allowed disabled:opacity-40 ${
                  actionModal.action === "escalate"
                    ? "bg-red-600 hover:bg-red-500"
                    : actionModal.action === "investigate"
                    ? "bg-purple-600 hover:bg-purple-500"
                    : "bg-green-600 hover:bg-green-500"
                }`}
              >
                {actionModal.submitting ? (
                  <span className="flex items-center gap-2">
                    <div className="h-3 w-3 animate-spin rounded-full border-2 border-white/30 border-t-white" />
                    Submitting...
                  </span>
                ) : (
                  `Confirm ${
                    actionModal.action === "escalate"
                      ? "Escalation"
                      : actionModal.action === "investigate"
                      ? "Investigation"
                      : "Dismissal"
                  }`
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
