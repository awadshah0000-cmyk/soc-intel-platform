"use client";

import { useState, useEffect, useCallback } from "react";
import type { IncidentSLAStatus } from "@/types";
import { getIncidentSLAStatus } from "@/lib/api";

// ── Color helpers ──────────────────────────────────────────────────────

const STATUS_COLORS: Record<string, string> = {
  ok: "text-green-400 border-green-500/30 bg-green-500/10",
  warning: "text-amber-400 border-amber-500/30 bg-amber-500/10",
  breached: "text-red-400 border-red-500/30 bg-red-500/10",
  achieved: "text-sky-400 border-sky-500/30 bg-sky-500/10",
  no_policy: "text-soc-400 border-soc-600/30 bg-soc-700/50",
};

const STATUS_LABELS: Record<string, string> = {
  ok: "On Track",
  warning: "At Risk",
  breached: "Breached",
  achieved: "Achieved",
  no_policy: "No SLA",
};

const STATUS_ICONS: Record<string, string> = {
  ok: "✓",
  warning: "⚠",
  breached: "✗",
  achieved: "★",
  no_policy: "—",
};

// ── Format helpers ─────────────────────────────────────────────────────

function formatRemaining(seconds: number | null): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 0) return "OVERDUE";
  if (seconds === 0) return "Done";

  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;

  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
}

function formatDeadline(isoStr: string | null): string {
  if (!isoStr) return "—";
  try {
    const d = new Date(isoStr);
    return d.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return isoStr;
  }
}

// ── SLA Status Badge ─────────────────────────────────────────────────

export function SLAStatusBadge({
  type,
  status,
}: {
  type: "response" | "resolution";
  status: string;
}) {
  const colors = STATUS_COLORS[status] || STATUS_COLORS.no_policy;
  const label = STATUS_LABELS[status] || "Unknown";
  const icon = STATUS_ICONS[status] || "?";

  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium border ${colors}`}
      title={`${type === "response" ? "Response" : "Resolution"} SLA: ${label}`}
    >
      <span className="text-[10px] leading-none">{icon}</span>
      {label}
    </span>
  );
}

// ── SLA Countdown Timer ──────────────────────────────────────────────

export function SLACountdownTimer({
  seconds,
  deadline,
  status,
}: {
  seconds: number | null;
  deadline: string | null;
  status: string;
}) {
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    if (seconds === null || seconds <= 0) return;
    const interval = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(interval);
  }, [seconds]);

  // Recalculate actual remaining from deadline if possible
  let remaining = seconds;
  if (deadline && seconds !== null && seconds > 0) {
    const deadlineMs = new Date(deadline).getTime();
    remaining = Math.max(0, Math.floor((deadlineMs - now) / 1000));
  }

  const isWarning = status === "warning";
  const isBreached = status === "breached" || (seconds !== null && seconds < 0);
  const isAchieved = status === "achieved";
  const isNoPolicy = status === "no_policy";

  return (
    <div
      className={`
        font-mono text-sm tabular-nums
        ${isBreached ? "text-red-400 animate-pulse" : ""}
        ${isWarning ? "text-amber-400" : ""}
        ${isAchieved ? "text-sky-400" : ""}
        ${isNoPolicy ? "text-soc-500" : ""}
        ${!isBreached && !isWarning && !isAchieved && !isNoPolicy ? "text-green-400" : ""}
      `}
    >
      {isAchieved ? (
        <span className="flex items-center gap-1">
          <span className="text-xs">★</span> Completed
        </span>
      ) : isNoPolicy ? (
        <span className="text-xs">No SLA policy</span>
      ) : (
        <span className="flex items-center gap-1">
          {isBreached && <span className="text-xs">✗</span>}
          {isWarning && <span className="text-xs">⚠</span>}
          {formatRemaining(isBreached ? seconds : remaining)}
        </span>
      )}
    </div>
  );
}

// ── SLA Progress Bar ────────────────────────────────────────────────

export function SLAProgressBar({
  seconds,
  totalMinutes,
  status,
}: {
  seconds: number | null;
  totalMinutes: number | null;
  status: string;
}) {
  if (seconds === null || seconds === undefined || !totalMinutes) return null;

  const totalSeconds = totalMinutes * 60;
  const elapsed = totalSeconds - Math.max(0, seconds);
  const pct = Math.min(100, (elapsed / totalSeconds) * 100);

  const isBreached = status === "breached" || seconds < 0;
  const isWarning = status === "warning";

  const barColor = isBreached
    ? "bg-red-500"
    : isWarning
      ? "bg-amber-500"
      : "bg-emerald-500";

  return (
    <div className="w-full h-1.5 bg-soc-700 rounded-full overflow-hidden">
      <div
        className={`h-full rounded-full transition-all duration-1000 ${barColor}`}
        style={{ width: `${isBreached ? 100 : pct}%` }}
      />
    </div>
  );
}

// ── Full SLA Status Panel ───────────────────────────────────────────

export function SLAPanel({
  incidentId,
  initialSla,
}: {
  incidentId: string;
  initialSla?: IncidentSLAStatus | null;
}) {
  const [sla, setSla] = useState<IncidentSLAStatus | null>(initialSla || null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(!initialSla);

  const fetchSLA = useCallback(async () => {
    try {
      const data = await getIncidentSLAStatus(incidentId);
      setSla(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load SLA");
    } finally {
      setLoading(false);
    }
  }, [incidentId]);

  useEffect(() => {
    if (!initialSla) fetchSLA();
  }, [fetchSLA, initialSla]);

  // Refresh every 30 seconds for live countdown
  useEffect(() => {
    if (!sla || sla.breaches.length > 0) return;
    const interval = setInterval(fetchSLA, 30000);
    return () => clearInterval(interval);
  }, [fetchSLA, sla]);

  if (loading) {
    return (
      <div className="bg-soc-800/50 border border-soc-700 rounded-lg p-4 animate-pulse">
        <div className="h-4 bg-soc-700 rounded w-24 mb-3" />
        <div className="h-3 bg-soc-700 rounded w-full mb-2" />
        <div className="h-3 bg-soc-700 rounded w-3/4" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="bg-soc-800/50 border border-red-500/20 rounded-lg p-4">
        <p className="text-xs text-red-400">{error}</p>
      </div>
    );
  }

  if (!sla) return null;

  return (
    <div className="bg-soc-800/50 border border-soc-700 rounded-lg p-4 space-y-3">
      {/* Header */}
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-semibold text-soc-300 uppercase tracking-wider">
          SLA Status
        </h3>
        {sla.breached && (
          <span className="text-[10px] font-bold text-red-400 bg-red-500/10 px-2 py-0.5 rounded-full border border-red-500/30">
            BREACHED
          </span>
        )}
      </div>

      {/* Policy name */}
      {sla.sla_policy_name && (
        <p className="text-xs text-soc-400">
          Policy: <span className="text-soc-200">{sla.sla_policy_name}</span>
        </p>
      )}

      {/* Response SLA */}
      <div className="space-y-1">
        <div className="flex items-center justify-between">
          <span className="text-xs text-soc-400">Response</span>
          <div className="flex items-center gap-2">
            <SLACountdownTimer
              seconds={sla.response_remaining_seconds}
              deadline={sla.deadline_response}
              status={sla.response_status}
            />
            <SLAStatusBadge type="response" status={sla.response_status} />
          </div>
        </div>
        <SLAProgressBar
          seconds={sla.response_remaining_seconds}
          totalMinutes={sla.response_time_minutes}
          status={sla.response_status}
        />
        {sla.deadline_response && (
          <p className="text-[10px] text-soc-500">
            Deadline: {formatDeadline(sla.deadline_response)}
          </p>
        )}
        {sla.first_response_at && (
          <p className="text-[10px] text-green-400/70">
            First response: {formatDeadline(sla.first_response_at)}
          </p>
        )}
      </div>

      {/* Resolution SLA */}
      <div className="space-y-1">
        <div className="flex items-center justify-between">
          <span className="text-xs text-soc-400">Resolution</span>
          <div className="flex items-center gap-2">
            <SLACountdownTimer
              seconds={sla.resolution_remaining_seconds}
              deadline={sla.deadline_resolution}
              status={sla.resolution_status}
            />
            <SLAStatusBadge type="resolution" status={sla.resolution_status} />
          </div>
        </div>
        <SLAProgressBar
          seconds={sla.resolution_remaining_seconds}
          totalMinutes={sla.resolution_time_minutes}
          status={sla.resolution_status}
        />
        {sla.deadline_resolution && (
          <p className="text-[10px] text-soc-500">
            Deadline: {formatDeadline(sla.deadline_resolution)}
          </p>
        )}
        {sla.resolution_at && (
          <p className="text-[10px] text-sky-400/70">
            Resolved: {formatDeadline(sla.resolution_at)}
          </p>
        )}
      </div>

      {/* Breach history */}
      {sla.breaches.length > 0 && (
        <div className="pt-2 border-t border-soc-700">
          <p className="text-[10px] font-medium text-red-400/80 uppercase tracking-wider mb-1">
            Breach History
          </p>
          <div className="space-y-1">
            {sla.breaches.map((breach) => (
              <div
                key={breach.id}
                className="flex items-center justify-between text-[11px] text-soc-400"
              >
                <span className="capitalize">{breach.breach_type}</span>
                <span>{formatDeadline(breach.breached_at)}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
