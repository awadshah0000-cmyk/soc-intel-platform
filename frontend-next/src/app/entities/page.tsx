"use client";

import { useState, useEffect, useCallback } from "react";
import { useRouter } from "next/navigation";
import {
  Search,
  Target,
  Globe,
  Hash,
  Monitor,
  User,
  Server,
  ExternalLink,
  AlertTriangle,
} from "lucide-react";
import type { EntityResponse } from "@/types";
import { searchEntities } from "@/lib/api";

const TYPE_ICONS: Record<string, React.ReactNode> = {
  ip: <Globe className="h-4 w-4 text-blue-400" />,
  domain: <Globe className="h-4 w-4 text-purple-400" />,
  hash: <Hash className="h-4 w-4 text-amber-400" />,
  hostname: <Monitor className="h-4 w-4 text-emerald-400" />,
  username: <User className="h-4 w-4 text-cyan-400" />,
  process: <Server className="h-4 w-4 text-orange-400" />,
};

const ENTITY_TYPES = [
  { value: "", label: "All Types" },
  { value: "ip", label: "IP Addresses" },
  { value: "domain", label: "Domains" },
  { value: "hash", label: "Hashes" },
  { value: "hostname", label: "Hostnames" },
  { value: "username", label: "Usernames" },
  { value: "process", label: "Processes" },
];

export default function EntitySearchPage() {
  const router = useRouter();
  const [entities, setEntities] = useState<EntityResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  const pageSize = 20;

  const fetchEntities = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await searchEntities({
        q: searchQuery || undefined,
        entity_type: typeFilter || undefined,
        limit: pageSize,
        offset: page * pageSize,
      });
      setEntities(data.items);
      setTotal(data.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load entities");
    } finally {
      setLoading(false);
    }
  }, [searchQuery, typeFilter, page]);

  useEffect(() => {
    fetchEntities();
  }, [fetchEntities]);

  const totalPages = Math.ceil(total / pageSize);

  return (
    <div className="min-h-screen bg-soc-900">
      <header className="glass-panel sticky top-0 z-20 border-b border-soc-700/50 px-6 py-3">
        <div className="mx-auto flex max-w-7xl items-center justify-between">
          <div className="flex items-center gap-2">
            <Target className="h-5 w-5 text-blue-400" />
            <h1 className="text-sm font-semibold text-soc-100">Entity Registry</h1>
            <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs text-soc-400">
              {total}
            </span>
          </div>
          <button
            onClick={() => router.push("/")}
            className="rounded-lg border border-soc-700/50 px-3 py-1.5 text-xs text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200"
          >
            Dashboard
          </button>
        </div>
      </header>

      <div className="mx-auto max-w-7xl p-6 space-y-4">
        {/* Filters */}
        <div className="glass-panel rounded-xl p-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative flex-1 min-w-[200px] max-w-sm">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-soc-500" />
              <input
                type="text"
                placeholder="Search by value..."
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setPage(0);
                }}
                className="w-full rounded-lg border border-soc-700/50 bg-soc-800/60 py-2 pl-10 pr-3 text-sm text-soc-200 placeholder-soc-500 outline-none transition-colors focus:border-blue-500/50 focus:ring-1 focus:ring-blue-500/20"
              />
            </div>
            <select
              value={typeFilter}
              onChange={(e) => {
                setTypeFilter(e.target.value);
                setPage(0);
              }}
              className="rounded-lg border border-soc-700/50 bg-soc-800/60 px-3 py-2 text-sm text-soc-300 outline-none transition-colors focus:border-blue-500/50"
            >
              {ENTITY_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
            <button
              onClick={fetchEntities}
              className="rounded-lg border border-soc-700/50 px-4 py-2 text-xs text-soc-400 hover:border-soc-600 hover:text-soc-200"
            >
              Refresh
            </button>
          </div>
        </div>

        {/* Entity list */}
        <div className="glass-panel rounded-xl overflow-hidden">
          {loading ? (
            <div className="flex items-center justify-center py-20">
              <div className="h-6 w-6 animate-spin rounded-full border-2 border-soc-600 border-t-blue-500" />
            </div>
          ) : error ? (
            <div className="flex flex-col items-center justify-center py-16">
              <AlertTriangle className="mb-2 h-8 w-8 text-red-500/60" />
              <p className="text-sm text-red-400/80">{error}</p>
              <button onClick={fetchEntities} className="mt-2 text-xs text-blue-400 hover:text-blue-300">
                Retry
              </button>
            </div>
          ) : entities.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-20">
              <Target className="mb-2 h-10 w-10 text-soc-600" />
              <p className="text-sm text-soc-500">No entities found</p>
              <button
                onClick={() => {
                  setSearchQuery("");
                  setTypeFilter("");
                }}
                className="mt-2 text-xs text-blue-400 hover:text-blue-300"
              >
                Clear filters
              </button>
            </div>
          ) : (
            <div className="divide-y divide-soc-700/30">
              {entities.map((entity) => (
                <button
                  key={entity.id}
                  onClick={() => router.push(`/entities/${entity.id}`)}
                  className="flex w-full items-center justify-between px-5 py-3.5 text-left transition-colors hover:bg-soc-700/20"
                >
                  <div className="flex items-center gap-3 min-w-0 flex-1">
                    <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-soc-800/80">
                      {TYPE_ICONS[entity.entity_type] || <Target className="h-4 w-4 text-soc-400" />}
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-soc-100 font-mono truncate">
                        {entity.value}
                      </p>
                      <p className="text-xs text-soc-500">{entity.entity_type}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 flex-shrink-0">
                    <span className="text-[10px] text-soc-600">
                      {entity.last_seen
                        ? new Date(entity.last_seen).toLocaleDateString()
                        : ""}
                    </span>
                    <ExternalLink className="h-3.5 w-3.5 text-soc-500" />
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Pagination */}
        {totalPages > 1 && (
          <div className="flex items-center justify-between">
            <span className="text-xs text-soc-500">
              Page {page + 1} of {totalPages} ({total} total)
            </span>
            <div className="flex items-center gap-1">
              <button
                onClick={() => setPage((p) => Math.max(0, p - 1))}
                disabled={page === 0}
                className="rounded-lg border border-soc-700/50 px-3 py-1.5 text-xs text-soc-400 hover:border-soc-600 hover:text-soc-200 disabled:cursor-not-allowed disabled:opacity-40"
              >
                Previous
              </button>
              {Array.from({ length: Math.min(totalPages, 5) }, (_, i) => {
                const start = Math.max(0, Math.min(page - 2, totalPages - 5));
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
                className="rounded-lg border border-soc-700/50 px-3 py-1.5 text-xs text-soc-400 hover:border-soc-600 hover:text-soc-200 disabled:cursor-not-allowed disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
