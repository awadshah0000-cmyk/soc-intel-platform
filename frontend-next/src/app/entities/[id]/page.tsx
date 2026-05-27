"use client";

import { useState, useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  AlertTriangle,
  Target,
  Shield,
  ExternalLink,
  Clock,
  Activity,
  Search,
  Hash,
  Globe,
  Monitor,
  User,
  Server,
} from "lucide-react";
import type { EntityProfile as EntityProfileType } from "@/lib/api";
import { getEntityProfile } from "@/lib/api";

const TYPE_ICONS: Record<string, React.ReactNode> = {
  ip: <Globe className="h-4 w-4 text-blue-400" />,
  domain: <Globe className="h-4 w-4 text-purple-400" />,
  hash: <Hash className="h-4 w-4 text-amber-400" />,
  hostname: <Monitor className="h-4 w-4 text-emerald-400" />,
  username: <User className="h-4 w-4 text-cyan-400" />,
  process: <Server className="h-4 w-4 text-orange-400" />,
};

const SEVERITY_COLORS: Record<string, string> = {
  critical: "bg-severity-critical",
  high: "bg-severity-high",
  medium: "bg-severity-medium",
  low: "bg-severity-low",
};

function EntityIcon({ type }: { type: string }) {
  return TYPE_ICONS[type] || <Target className="h-4 w-4 text-soc-400" />;
}

export default function EntityProfilePage() {
  const params = useParams();
  const router = useRouter();
  const entityId = params.id as string;

  const [entity, setEntity] = useState<EntityProfileType | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!entityId) return;
    setLoading(true);
    setError(null);
    getEntityProfile(entityId)
      .then(setEntity)
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load entity"),
      )
      .finally(() => setLoading(false));
  }, [entityId]);

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-soc-900">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-soc-600 border-t-blue-500" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-soc-900">
        <AlertTriangle className="h-10 w-10 text-red-500/60" />
        <p className="text-sm text-red-400/80">{error}</p>
        <button
          onClick={() => router.back()}
          className="rounded-lg border border-soc-700/50 px-4 py-2 text-xs text-soc-400 hover:border-soc-600 hover:text-soc-200"
        >
          Go Back
        </button>
      </div>
    );
  }

  if (!entity) return null;

  return (
    <div className="min-h-screen bg-soc-900">
      {/* Header */}
      <header className="glass-panel sticky top-0 z-20 border-b border-soc-700/50 px-6 py-3">
        <div className="mx-auto flex max-w-7xl items-center justify-between">
          <div className="flex items-center gap-3">
            <button
              onClick={() => router.push("/entities")}
              className="rounded-lg border border-soc-700/50 p-1.5 text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200"
            >
              <ArrowLeft className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2">
              {EntityIcon({ type: entity.entity_type })}
              <h1 className="text-sm font-semibold text-soc-100">Entity Profile</h1>
            </div>
          </div>
          <span className="rounded-full bg-soc-800/80 px-3 py-1 text-xs text-soc-400">
            {entity.entity_type}
          </span>
        </div>
      </header>

      <div className="mx-auto max-w-7xl space-y-6 p-6">
        {/* Entity Overview */}
        <div className="glass-panel rounded-xl overflow-hidden">
          <div className="border-b border-soc-700/50 px-6 py-4">
            <div className="flex items-start gap-4">
              <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-soc-800/80">
                {EntityIcon({ type: entity.entity_type })}
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-0.5">
                  <span className="text-xs font-medium uppercase tracking-wider text-soc-400">
                    {entity.entity_type}
                  </span>
                </div>
                <h2 className="text-lg font-bold text-soc-100 font-mono break-all">
                  {entity.value}
                </h2>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-4 divide-x divide-soc-700/30">
            <div className="px-6 py-4 text-center">
              <p className="text-2xl font-bold text-soc-100">{entity.alert_count}</p>
              <p className="text-xs text-soc-400 mt-0.5">Alerts</p>
            </div>
            <div className="px-6 py-4 text-center">
              <p className="text-2xl font-bold text-soc-100">{entity.incident_count}</p>
              <p className="text-xs text-soc-400 mt-0.5">Incidents</p>
            </div>
            <div className="px-6 py-4 text-center">
              <p className="text-sm font-bold text-soc-300">
                {entity.first_seen
                  ? new Date(entity.first_seen).toLocaleDateString()
                  : "—"}
              </p>
              <p className="text-xs text-soc-400 mt-0.5">First Seen</p>
            </div>
            <div className="px-6 py-4 text-center">
              <p className="text-sm font-bold text-soc-300">
                {entity.last_seen
                  ? new Date(entity.last_seen).toLocaleDateString()
                  : "—"}
              </p>
              <p className="text-xs text-soc-400 mt-0.5">Last Seen</p>
            </div>
          </div>
        </div>

        {/* Content grid */}
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Linked Incidents */}
          <div className="glass-panel rounded-xl overflow-hidden">
            <div className="border-b border-soc-700/50 px-5 py-3">
              <div className="flex items-center gap-2">
                <Shield className="h-4 w-4 text-blue-400" />
                <h3 className="text-sm font-semibold text-soc-100">Linked Incidents</h3>
                <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs text-soc-400">
                  {entity.incidents.length}
                </span>
              </div>
            </div>
            <div className="divide-y divide-soc-700/30 max-h-80 overflow-y-auto">
              {entity.incidents.map((inc) => (
                <button
                  key={inc.id}
                  onClick={() => router.push(`/investigation/${inc.id}`)}
                  className="flex w-full items-center justify-between px-5 py-3 text-left transition-colors hover:bg-soc-700/20"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span
                        className={`inline-block h-2 w-2 flex-shrink-0 rounded-full ${
                          SEVERITY_COLORS[inc.severity] || "bg-soc-500"
                        }`}
                      />
                      <p className="text-sm font-medium text-soc-200 truncate">
                        {inc.title}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 mt-0.5 ml-4">
                      <span className="text-xs text-soc-500 capitalize">{inc.status}</span>
                      <span className="text-[10px] text-soc-600">·</span>
                      <span className="text-[10px] text-soc-600">
                        {inc.created_at
                          ? new Date(inc.created_at).toLocaleDateString()
                          : ""}
                      </span>
                    </div>
                  </div>
                  <ExternalLink className="h-3.5 w-3.5 flex-shrink-0 text-soc-500" />
                </button>
              ))}
              {entity.incidents.length === 0 && (
                <div className="px-5 py-8 text-center">
                  <p className="text-sm text-soc-500">No linked incidents</p>
                </div>
              )}
            </div>
          </div>

          {/* Alert Timeline */}
          <div className="glass-panel rounded-xl overflow-hidden">
            <div className="border-b border-soc-700/50 px-5 py-3">
              <div className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-emerald-400" />
                <h3 className="text-sm font-semibold text-soc-100">Alert Timeline</h3>
                <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs text-soc-400">
                  {entity.alerts.length}
                </span>
              </div>
            </div>
            <div className="divide-y divide-soc-700/30 max-h-80 overflow-y-auto">
              {entity.alerts.map((alert) => (
                <div key={alert.id} className="px-5 py-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-2.5 min-w-0 flex-1">
                      <span
                        className={`mt-1 inline-block h-2 w-2 flex-shrink-0 rounded-full ${
                          SEVERITY_COLORS[alert.severity] || "bg-soc-500"
                        }`}
                      />
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-soc-200 truncate">
                          {alert.title || alert.source}
                        </p>
                        <div className="flex items-center gap-2 mt-0.5">
                          <span className="text-xs text-soc-500">{alert.source}</span>
                          <span className="text-[10px] text-soc-600">·</span>
                          <span className="text-xs text-soc-500 capitalize">
                            {alert.severity}
                          </span>
                        </div>
                        {alert.incident_id && (
                          <button
                            onClick={() =>
                              router.push(`/investigation/${alert.incident_id}`)
                            }
                            className="mt-1 flex items-center gap-1 text-[10px] text-blue-400 hover:text-blue-300"
                          >
                            View incident <ExternalLink className="h-2.5 w-2.5" />
                          </button>
                        )}
                      </div>
                    </div>
                    <span className="flex-shrink-0 text-[10px] text-soc-600">
                      {alert.created_at
                        ? new Date(alert.created_at).toLocaleDateString()
                        : "—"}
                    </span>
                  </div>
                </div>
              ))}
              {entity.alerts.length === 0 && (
                <div className="px-5 py-8 text-center">
                  <p className="text-sm text-soc-500">No alerts found</p>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
