"use client";

import { useState, useEffect, useCallback } from "react";
import {
  ArrowUp,
  AlertTriangle,
  Shield,
  ShieldAlert,
  ShieldOff,
  ChevronDown,
  ChevronUp,
  Clock,
  User,
  Loader2,
  Siren,
} from "lucide-react";
import type { EscalationEvent, IncidentEscalationStatus } from "@/types";
import { getIncidentEscalationStatus } from "@/lib/api";

const ESCALATION_LEVEL_COLORS: Record<number, string> = {
  0: "border-soc-600/30 bg-soc-800/50 text-soc-400",
  1: "border-amber-500/30 bg-amber-500/10 text-amber-400",
  2: "border-red-500/30 bg-red-500/10 text-red-400",
};

const ESCALATION_LEVEL_LABELS: Record<number, string> = {
  0: "None",
  1: "Manager",
  2: "Admin",
};

function EscalationBadge({ level }: { level: number }) {
  const color = ESCALATION_LEVEL_COLORS[level] || ESCALATION_LEVEL_COLORS[0];
  const label = ESCALATION_LEVEL_LABELS[level] || "Unknown";

  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${color}`}
    >
      {level === 0 ? (
        <ShieldOff className="h-3 w-3" />
      ) : level === 1 ? (
        <Shield className="h-3 w-3" />
      ) : (
        <ShieldAlert className="h-3 w-3" />
      )}
      {level > 0 ? `Level ${level} — ${label}` : label}
    </span>
  );
}

function EscalationTimeline({ events }: { events: EscalationEvent[] }) {
  if (events.length === 0) {
    return (
      <div className="py-4 text-center">
        <p className="text-xs text-soc-500">No escalation events</p>
      </div>
    );
  }

  return (
    <div className="space-y-0">
      {events.map((event, idx) => {
        const isLast = idx === events.length - 1;
        return (
          <div key={event.id} className="relative flex gap-3 pb-4 pl-5">
            {/* Timeline connector */}
            {!isLast && (
              <div className="absolute left-[7px] top-[18px] bottom-0 w-px bg-soc-700/50" />
            )}
            {/* Dot */}
            <div
              className={`absolute left-0 top-1.5 h-3.5 w-3.5 rounded-full border-2 ${
                event.escalation_level >= 2
                  ? "border-red-500 bg-red-500/20"
                  : event.escalation_level >= 1
                  ? "border-amber-500 bg-amber-500/20"
                  : "border-soc-500 bg-soc-700/50"
              }`}
            />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs font-medium text-soc-200">
                  Level {event.escalation_level}
                </span>
                {event.escalated_from_role && (
                  <>
                    <span className="text-[10px] text-soc-500">
                      {event.escalated_from_role}
                    </span>
                    <ArrowUp className="h-3 w-3 text-soc-500" />
                  </>
                )}
                <span className="text-[10px] font-medium text-soc-300">
                  {event.escalated_to_role}
                </span>
              </div>
              {event.reason && (
                <p className="mt-0.5 text-[10px] text-soc-400 line-clamp-2">
                  {event.reason}
                </p>
              )}
              {event.triggered_at && (
                <p className="mt-0.5 text-[10px] text-soc-600">
                  {new Date(event.triggered_at).toLocaleString()}
                </p>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function EscalationPanel({ incidentId }: { incidentId: string }) {
  const [status, setStatus] = useState<IncidentEscalationStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);

  const fetchStatus = useCallback(async () => {
    if (!incidentId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await getIncidentEscalationStatus(incidentId);
      setStatus(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load escalation status");
    } finally {
      setLoading(false);
    }
  }, [incidentId]);

  useEffect(() => {
    fetchStatus();
  }, [fetchStatus]);

  const level = status?.escalation_level ?? 0;
  const hasActiveEscalation = level > 0;

  return (
    <div
      className={`glass-panel rounded-xl overflow-hidden border ${
        hasActiveEscalation
          ? "border-amber-500/30"
          : "border-soc-700/50"
      }`}
    >
      {/* Header */}
      <button
        onClick={() => setExpanded(!expanded)}
        className="flex w-full items-center justify-between px-4 py-3 transition-colors hover:bg-soc-700/10"
      >
        <div className="flex items-center gap-2">
          {hasActiveEscalation ? (
            <Siren className="h-4 w-4 text-amber-400" />
          ) : (
            <Shield className="h-4 w-4 text-soc-400" />
          )}
          <h3 className="text-xs font-semibold text-soc-100">Escalation</h3>
        </div>
        <div className="flex items-center gap-2">
          {loading ? (
            <Loader2 className="h-3 w-3 animate-spin text-soc-500" />
          ) : (
            <EscalationBadge level={level} />
          )}
          {expanded ? (
            <ChevronUp className="h-3.5 w-3.5 text-soc-500" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5 text-soc-500" />
          )}
        </div>
      </button>

      {/* Error state */}
      {error && (
        <div className="px-4 pb-3">
          <div className="flex items-center gap-2 rounded-lg bg-red-500/5 px-3 py-2">
            <AlertTriangle className="h-3 w-3 text-red-400/60" />
            <p className="text-[10px] text-red-400/60">{error}</p>
          </div>
        </div>
      )}

      {/* Expanded content */}
      {expanded && !error && (
        <div className="border-t border-soc-700/30 px-4 pb-3">
          {/* Current level info */}
          {hasActiveEscalation && (
            <div className="mb-3 mt-2 rounded-lg bg-amber-500/5 px-3 py-2">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                <p className="text-[10px] text-amber-300">
                  Incident escalated to{" "}
                  <span className="font-semibold">{status?.escalated_to_role}</span>
                </p>
              </div>
              {status?.escalated_at && (
                <p className="mt-1 text-[10px] text-soc-500">
                  <Clock className="inline h-3 w-3 mr-0.5" />
                  {new Date(status.escalated_at).toLocaleString()}
                </p>
              )}
            </div>
          )}

          {/* Escalation history timeline */}
          <h4 className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-soc-500">
            Escalation History ({status?.current_events.length ?? 0})
          </h4>
          <EscalationTimeline events={status?.current_events ?? []} />
        </div>
      )}
    </div>
  );
}
