"use client";

import { useState, useEffect } from "react";
import {
  Activity,
  AlertTriangle,
  ShieldAlert,
  TrendingUp,
  TrendingDown,
  Minus,
  Eye,
  Siren,
} from "lucide-react";
import { getIncidents } from "@/lib/api";

interface MetricCardProps {
  label: string;
  value: string | number;
  change?: number;
  trend?: "up" | "down" | "neutral";
  icon: React.ReactNode;
  accent?: string;
}

function MetricCard({
  label,
  value,
  change,
  trend,
  icon,
  accent = "border-soc-700/50",
}: MetricCardProps) {
  const TrendIcon =
    trend === "up"
      ? TrendingUp
      : trend === "down"
      ? TrendingDown
      : Minus;

  const trendColor =
    trend === "up"
      ? "text-severity-critical"
      : trend === "down"
      ? "text-severity-low"
      : "text-soc-400";

  return (
    <div
      className={`glass-panel group relative overflow-hidden rounded-xl border ${accent} transition-all duration-200 hover:border-soc-600 hover:shadow-lg`}
    >
      <div className="relative z-10 p-4">
        <div className="flex items-start justify-between">
          <div className="rounded-lg bg-soc-800/80 p-2 text-soc-400 transition-colors group-hover:text-soc-200">
            {icon}
          </div>
          {change !== undefined && trend && (
            <div
              className={`flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${trendColor} bg-soc-800/60`}
            >
              <TrendIcon className="h-3 w-3" />
              <span>
                {change > 0 ? "+" : ""}
                {change}%
              </span>
            </div>
          )}
        </div>
        <div className="mt-3">
          <p className="text-2xl font-bold tracking-tight text-soc-100">
            {value}
          </p>
          <p className="mt-0.5 text-xs text-soc-400">{label}</p>
        </div>
      </div>
      {/* Subtle gradient accent */}
      <div className="absolute -right-8 -top-8 h-24 w-24 rounded-full opacity-[0.03] transition-opacity group-hover:opacity-[0.06]" />
    </div>
  );
}

export default function ThreatTelemetry() {
  const [metrics, setMetrics] = useState({
    total: 0,
    critical: 0,
    investigating: 0,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchMetrics = () => {
    setLoading(true);
    Promise.all([
      getIncidents({ limit: 1 }),
      getIncidents({ severity: "critical", limit: 1 }),
      getIncidents({ status: "under_investigation", limit: 1 }),
    ])
      .then(([all, critical, investigating]) => {
        setMetrics({
          total: all.total,
          critical: critical.total,
          investigating: investigating.total,
        });
        setError(null);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load metrics");
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    fetchMetrics();
  }, []);

  return (
    <div>
      <div className="flex items-center justify-between gap-2 mb-4">
        <div className="flex items-center gap-2">
          <Activity className="h-5 w-5 text-emerald-400" />
          <h2 className="text-sm font-semibold text-soc-100">
            Threat Telemetry
          </h2>
          {loading && (
            <div className="h-3 w-3 animate-spin rounded-full border border-soc-600 border-t-soc-300" />
          )}
          {error && (
            <button
              onClick={fetchMetrics}
              className="text-xs text-red-400 hover:text-red-300"
            >
              Retry
            </button>
          )}
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Total Incidents"
          value={metrics.total}
          icon={<AlertTriangle className="h-4 w-4" />}
          accent="border-amber-500/20"
        />

        <MetricCard
          label="Critical Alerts"
          value={metrics.critical}
          icon={<Siren className="h-4 w-4" />}
          accent="border-red-500/20"
        />

        <MetricCard
          label="Active Investigations"
          value={metrics.investigating}
          icon={<Eye className="h-4 w-4" />}
          accent="border-blue-500/20"
        />

        <MetricCard
          label="Open / Escalated"
          value={metrics.total - metrics.investigating}
          icon={<ShieldAlert className="h-4 w-4" />}
          accent="border-purple-500/20"
        />
      </div>
    </div>
  );
}
