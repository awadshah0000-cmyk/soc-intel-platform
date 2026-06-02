"use client";

import { useState, useEffect, useRef } from "react";
import {
  AlertTriangle,
  Siren,
  Flame,
  X,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Clock,
  Shield,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { alertWs } from "@/lib/websocket";

// ── Types ────────────────────────────────────────────────────────────

type AlertSeverity = "critical" | "high" | "medium" | "low";

interface LiveAlert {
  id: string;
  event: string;
  severity: AlertSeverity;
  title: string;
  message: string;
  incident_id?: string;
  timestamp: string;
}

// ── Severity config ──────────────────────────────────────────────────

const SEVERITY_CONFIG: Record<AlertSeverity, {
  label: string;
  border: string;
  bg: string;
  icon: React.ReactNode;
  text: string;
}> = {
  critical: {
    label: "CRITICAL",
    border: "border-red-500/50",
    bg: "bg-red-500/10",
    icon: <Siren className="h-3.5 w-3.5" />,
    text: "text-red-400",
  },
  high: {
    label: "HIGH",
    border: "border-orange-500/40",
    bg: "bg-orange-500/8",
    icon: <AlertTriangle className="h-3.5 w-3.5" />,
    text: "text-orange-400",
  },
  medium: {
    label: "MEDIUM",
    border: "border-yellow-500/30",
    bg: "bg-yellow-500/5",
    icon: <Flame className="h-3.5 w-3.5" />,
    text: "text-yellow-400",
  },
  low: {
    label: "INFO",
    border: "border-blue-500/30",
    bg: "bg-blue-500/5",
    icon: <Shield className="h-3.5 w-3.5" />,
    text: "text-blue-400",
  },
};

// ── Event severity mapping ───────────────────────────────────────────

function eventSeverity(event: string): AlertSeverity {
  if (event.includes("sla.breach")) return "critical";
  if (event.includes("analyst.overloaded")) return "high";
  if (event.includes("escalation.triggered")) {
    // Default escalation is medium; caller can override
    return "high";
  }
  if (event.includes("sla.at_risk")) return "medium";
  return "low";
}

function eventLabel(event: string): string {
  switch (event) {
    case "sla.breach.created":
      return "SLA Breach";
    case "sla.breached":
      return "SLA Breach";
    case "escalation.triggered":
      return "Escalation";
    case "analyst.overloaded":
      return "Overload Alert";
    default:
      return event;
  }
}

function formatTimeAgo(dateStr: string): string {
  const now = Date.now();
  const date = new Date(dateStr).getTime();
  const diffMs = now - date;
  const diffSec = Math.floor(diffMs / 1000);
  if (diffSec < 60) return "just now";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return new Date(dateStr).toLocaleDateString();
}

const MAX_ALERTS = 50;
const DISMISS_TIMEOUT_MS = 300_000; // 5 minutes auto-dismiss

// ── Main component ───────────────────────────────────────────────────

export function LiveAlertsBanner() {
  const router = useRouter();
  const [alerts, setAlerts] = useState<LiveAlert[]>([]);
  const [expanded, setExpanded] = useState(true);
  const [autoDismiss, setAutoDismiss] = useState(true);
  const dismissTimers = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map());
  const alertIdCounter = useRef(0);

  // ── Generate unique alert ID ──────────────────────────────────────
  const nextId = () => `alert-${++alertIdCounter.current}-${Date.now()}`;

  // ── WebSocket subscription ────────────────────────────────────────
  useEffect(() => {
    const unsub = alertWs.subscribe((event: any) => {
      if (!event.event) return;

      // Determine alert severtiy from event type
      const severity = eventSeverity(event.event);

      // Build alert from supported events
      let alert: LiveAlert | null = null;

      if (event.event === "sla.breach.created" || event.event === "sla.breached") {
        alert = {
          id: nextId(),
          event: event.event,
          severity,
          title: `SLA ${event.breach_type || "deadline"} breached`,
          message: `Incident ${(event.incident_id || "").slice(0, 8)} — severity ${event.severity_snapshot || "unknown"}`,
          incident_id: event.incident_id,
          timestamp: event.breached_at || new Date().toISOString(),
        };
      } else if (event.event === "escalation.triggered") {
        alert = {
          id: nextId(),
          event: event.event,
          severity: event.escalation_level >= 2 ? "critical" : "high",
          title: `Escalation level ${event.escalation_level} → ${event.escalated_to_role}`,
          message: event.reason || `Escalated to ${event.escalated_to_role}`,
          incident_id: event.incident_id,
          timestamp: new Date().toISOString(),
        };
      } else if (event.event === "analyst.overloaded") {
        alert = {
          id: nextId(),
          event: event.event,
          severity: "high",
          title: `Analyst overloaded: ${event.analyst_name || event.analyst_email}`,
          message: `${event.total_active} active incidents (threshold: ${event.overload_threshold})`,
          timestamp: new Date().toISOString(),
        };
      }

      if (alert) {
        setAlerts((prev) => [alert!, ...prev].slice(0, MAX_ALERTS));

        // Auto-dismiss after timeout
        if (autoDismiss) {
          const timer = setTimeout(() => {
            setAlerts((prev) => prev.filter((a) => a.id !== alert!.id));
            dismissTimers.current.delete(alert!.id);
          }, DISMISS_TIMEOUT_MS);
          dismissTimers.current.set(alert!.id, timer);
        }
      }
    });

    return () => {
      unsub();
      // Clear all dismiss timers
      for (const timer of dismissTimers.current.values()) {
        clearTimeout(timer);
      }
      dismissTimers.current.clear();
    };
  }, [autoDismiss]);

  // ── Clear alert ───────────────────────────────────────────────────
  const dismissAlert = (alertId: string) => {
    const timer = dismissTimers.current.get(alertId);
    if (timer) {
      clearTimeout(timer);
      dismissTimers.current.delete(alertId);
    }
    setAlerts((prev) => prev.filter((a) => a.id !== alertId));
  };

  // ── Clear all alerts ──────────────────────────────────────────────
  const clearAll = () => {
    for (const timer of dismissTimers.current.values()) {
      clearTimeout(timer);
    }
    dismissTimers.current.clear();
    setAlerts([]);
  };

  // ── Navigate to incident ──────────────────────────────────────────
  const handleNavigate = (incidentId?: string) => {
    if (incidentId) {
      router.push(`/investigation/${incidentId}`);
    }
  };

  // ── No alerts → don't render ──────────────────────────────────────
  if (alerts.length === 0) return null;

  // ── Group alerts by severity for display ──────────────────────────
  const severityOrder: AlertSeverity[] = ["critical", "high", "medium", "low"];
  const groupedBySeverity = severityOrder
    .map((sev) => ({
      severity: sev,
      items: alerts.filter((a) => a.severity === sev),
    }))
    .filter((g) => g.items.length > 0);

  const criticalCount = alerts.filter((a) => a.severity === "critical").length;
  const highCount = alerts.filter((a) => a.severity === "high").length;

  return (
    <div className="glass-panel rounded-xl overflow-hidden border border-amber-500/30 shadow-lg shadow-amber-500/5">
      {/* ── Header ────────────────────────────────────────────────── */}
      <div className="flex items-center justify-between px-4 py-2.5 bg-amber-500/5 border-b border-amber-500/20">
        <button
          onClick={() => setExpanded(!expanded)}
          className="flex items-center gap-2 flex-1"
        >
          <div className="flex items-center gap-1.5">
            {criticalCount > 0 && (
              <span className="flex h-5 items-center gap-1 rounded-full bg-red-500/15 px-2 text-[10px] font-semibold text-red-400">
                <Siren className="h-2.5 w-2.5" />
                {criticalCount}
              </span>
            )}
            {highCount > 0 && (
              <span className="flex h-5 items-center gap-1 rounded-full bg-orange-500/15 px-2 text-[10px] font-semibold text-orange-400">
                <AlertTriangle className="h-2.5 w-2.5" />
                {highCount}
              </span>
            )}
          </div>
          <span className="text-xs font-semibold text-soc-100">
            Live Alerts ({alerts.length})
          </span>
          {!expanded && (
            <span className="text-[10px] text-soc-500">
              {alerts.length} active
            </span>
          )}
        </button>
        <div className="flex items-center gap-1">
          <button
            onClick={() => setAutoDismiss(!autoDismiss)}
            className={`rounded px-1.5 py-0.5 text-[10px] transition-colors ${
              autoDismiss
                ? "text-soc-500 hover:text-soc-300"
                : "text-blue-400 bg-blue-500/10"
            }`}
            title={autoDismiss ? "Auto-dismiss enabled" : "Auto-dismiss disabled"}
          >
            <Clock className="h-3 w-3" />
          </button>
          <button
            onClick={clearAll}
            className="rounded px-1.5 py-0.5 text-[10px] text-soc-500 hover:text-soc-300 transition-colors"
            title="Dismiss all"
          >
            <X className="h-3 w-3" />
          </button>
          {expanded ? (
            <ChevronDown className="h-3 w-3 text-soc-400" />
          ) : (
            <ChevronUp className="h-3 w-3 text-soc-400" />
          )}
        </div>
      </div>

      {/* ── Alert groups by severity ──────────────────────────────── */}
      {expanded && (
        <div className="max-h-64 overflow-y-auto divide-y divide-soc-700/20">
          {groupedBySeverity.map((group) => (
            <div key={group.severity}>
              {/* Severity group header */}
              <div className="sticky top-0 z-10 flex items-center gap-1.5 px-4 py-1 bg-soc-800/95 backdrop-blur-sm border-b border-soc-700/20">
                {SEVERITY_CONFIG[group.severity].icon}
                <span className={`text-[10px] font-semibold uppercase ${SEVERITY_CONFIG[group.severity].text}`}>
                  {SEVERITY_CONFIG[group.severity].label}
                </span>
                <span className="text-[10px] text-soc-500">
                  {group.items.length}
                </span>
              </div>

              {/* Items in this severity group */}
              {group.items.map((alert) => (
                <div
                  key={alert.id}
                  className={`flex items-start gap-3 px-4 py-2.5 transition-colors hover:bg-soc-700/10 ${SEVERITY_CONFIG[group.severity].bg}`}
                >
                  {/* Severity indicator dot */}
                  <div className={`mt-1 h-2 w-2 rounded-full flex-shrink-0 ${
                    group.severity === "critical" ? "bg-red-500 shadow-[0_0_6px_rgba(239,68,68,0.5)]" :
                    group.severity === "high" ? "bg-orange-500" :
                    group.severity === "medium" ? "bg-yellow-500" :
                    "bg-blue-500"
                  }`} />

                  {/* Content */}
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-[10px] font-semibold uppercase text-soc-300">
                        {eventLabel(alert.event)}
                      </span>
                      <span className="text-[10px] text-soc-600">
                        {formatTimeAgo(alert.timestamp)}
                      </span>
                    </div>
                    <p className="text-xs font-medium text-soc-200 mt-0.5">
                      {alert.title}
                    </p>
                    <p className="text-[11px] text-soc-400 mt-0.5">
                      {alert.message}
                    </p>

                    {/* Actions row */}
                    <div className="flex items-center gap-2 mt-1.5">
                      {/* Navigate to incident */}
                      {alert.incident_id && (
                        <button
                          onClick={() => handleNavigate(alert.incident_id)}
                          className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] text-blue-400 hover:text-blue-300 hover:bg-blue-500/10 transition-colors"
                        >
                          <ExternalLink className="h-2.5 w-2.5" />
                          View incident
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Dismiss button */}
                  <button
                    onClick={() => dismissAlert(alert.id)}
                    className="flex-shrink-0 rounded p-0.5 text-soc-600 hover:text-soc-400 transition-colors"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default LiveAlertsBanner;
