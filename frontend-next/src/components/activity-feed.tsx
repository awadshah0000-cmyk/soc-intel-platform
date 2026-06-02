"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import {
  Clock,
  User,
  AlertTriangle,
  Shield,
  Activity,
  MessageSquare,
  Paperclip,
  ArrowUpRight,
  X,
  Filter,
  Loader2,
  RefreshCw,
} from "lucide-react";
import type { ActivityItem } from "@/types";
import { getActivity } from "@/lib/api";

// ── Source type configuration ────────────────────────────────────────

interface SourceTypeConfig {
  icon: React.FC<{ className?: string }>;
  color: string;
  label: string;
}

const SOURCE_TYPE_CONFIG: Record<string, SourceTypeConfig> = {
  timeline_event: {
    icon: Clock,
    color: "text-blue-400",
    label: "Timeline",
  },
  comment: {
    icon: MessageSquare,
    color: "text-cyan-400",
    label: "Comment",
  },
  attachment: {
    icon: Paperclip,
    color: "text-orange-400",
    label: "Attachment",
  },
};

function getSourceConfig(sourceType: string): SourceTypeConfig {
  return (
    SOURCE_TYPE_CONFIG[sourceType] ?? {
      icon: Activity,
      color: "text-soc-400",
      label: sourceType,
    }
  );
}

// ── Filter options ───────────────────────────────────────────────────

const FILTER_OPTIONS = [
  { value: "timeline_event", label: "Timeline", icon: Clock },
  { value: "comment", label: "Comments", icon: MessageSquare },
  { value: "attachment", label: "Attachments", icon: Paperclip },
];

// ── Event-type sub-labels for timeline events ────────────────────────

const EVENT_TYPE_LABELS: Record<string, string> = {
  "incident.created": "Created",
  "incident.assigned": "Assigned",
  "incident.reassigned": "Reassigned",
  "incident.status_changed": "Status Changed",
  "incident.escalated": "Escalated",
  "incident.closed": "Closed",
  "comment.created": "Comment",
  "comment.edited": "Comment Edited",
  "attachment.uploaded": "Uploaded",
};

function getEventLabel(eventType: string): string {
  return EVENT_TYPE_LABELS[eventType] ?? eventType;
}

// ── Component ────────────────────────────────────────────────────────

interface ActivityFeedProps {
  incidentId: string;
  refreshKey?: number;
}

export default function ActivityFeed({
  incidentId,
  refreshKey = 0,
}: ActivityFeedProps) {
  const [items, setItems] = useState<ActivityItem[]>([]);
  const [total, setTotal] = useState(0);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filterTypes, setFilterTypes] = useState<string[]>([]);
  const [showFilters, setShowFilters] = useState(false);
  const loaderRef = useRef<HTMLDivElement>(null);
  const limit = 25;

  const fetchActivity = useCallback(
    async (reset = false) => {
      const setLoader = reset ? setLoading : setLoadingMore;
      setLoader(true);
      setError(null);

      try {
        const resp = await getActivity(incidentId, {
          source_types:
            filterTypes.length > 0 ? filterTypes.join(",") : undefined,
          cursor: reset ? undefined : cursor ?? undefined,
          limit,
        });

        if (reset) {
          setItems(resp.items);
        } else if (cursor) {
          setItems((prev) => [...prev, ...resp.items]);
        }
        setTotal(resp.total);
        setCursor(resp.cursor);
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load activity",
        );
      } finally {
        setLoader(false);
      }
    },
    [incidentId, cursor, filterTypes, limit],
  );

  // Fetch on mount and when refreshKey or filters change
  useEffect(() => {
    setItems([]);
    setCursor(null);
    fetchActivity(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incidentId, refreshKey, filterTypes]);

  // Real-time polling: check for new activity every 10 seconds
  useEffect(() => {
    // Only poll when not filtering — filtered views auto-refresh on filter change
    if (filterTypes.length > 0) return;

    const interval = setInterval(async () => {
      try {
        const resp = await getActivity(incidentId, {
          limit: 5,
        });
        if (resp.items.length > 0) {
          setItems((prev) => {
            const existingIds = new Set(
              prev.map((item) => `${item.source_type}-${item.id}`),
            );
            const newItems = resp.items.filter(
              (item) => !existingIds.has(`${item.source_type}-${item.id}`),
            );
            if (newItems.length === 0) return prev;
            return [...newItems, ...prev];
          });
          if (resp.total > 0) setTotal(resp.total);
        }
      } catch {
        // Silently ignore polling errors
      }
    }, 10_000);

    return () => clearInterval(interval);
  }, [incidentId, filterTypes]);

  // Infinite scroll via IntersectionObserver
  useEffect(() => {
    const el = loaderRef.current;
    if (!el) return;

    const observer = new IntersectionObserver(
      (entries) => {
        if (
          entries[0].isIntersecting &&
          cursor &&
          !loading &&
          !loadingMore
        ) {
          fetchActivity(false);
        }
      },
      { threshold: 0.1 },
    );

    observer.observe(el);
    return () => observer.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cursor, loading, loadingMore]);

  const toggleFilter = (type: string) => {
    setFilterTypes((prev) =>
      prev.includes(type) ? prev.filter((t) => t !== type) : [...prev, type],
    );
  };

  const hasMore = cursor !== null;

  // ── Render ────────────────────────────────────────────────────────

  return (
    <div className="glass-panel rounded-xl overflow-hidden">
      {/* Header */}
      <div className="border-b border-soc-700/50 px-5 py-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-blue-400" />
            <h3 className="text-sm font-semibold text-soc-100">
              Activity Feed
            </h3>
            <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs text-soc-400">
              {total}
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            {loading && (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-soc-500" />
            )}
            <button
              onClick={() => setShowFilters(!showFilters)}
              className={`rounded-lg border p-1.5 transition-colors ${
                filterTypes.length > 0
                  ? "border-blue-500/40 bg-blue-500/10 text-blue-400"
                  : "border-soc-700/50 text-soc-500 hover:border-soc-600 hover:text-soc-300"
              }`}
              title="Filter by source type"
            >
              <Filter className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* Filter chips */}
        {showFilters && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {FILTER_OPTIONS.map((opt) => {
              const Icon = opt.icon;
              return (
                <button
                  key={opt.value}
                  onClick={() => toggleFilter(opt.value)}
                  className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-medium transition-colors ${
                    filterTypes.includes(opt.value)
                      ? "border-blue-500/40 bg-blue-500/15 text-blue-400"
                      : "border-soc-700/50 text-soc-400 hover:border-soc-600 hover:text-soc-300"
                  }`}
                >
                  <Icon className="h-3 w-3" />
                  {opt.label}
                </button>
              );
            })}
            {filterTypes.length > 0 && (
              <button
                onClick={() => setFilterTypes([])}
                className="rounded-full border border-soc-700/50 px-2.5 py-0.5 text-[10px] font-medium text-soc-500 hover:border-red-500/30 hover:text-red-400"
              >
                Clear all
              </button>
            )}
          </div>
        )}
      </div>

      {/* Activity list */}
      <div className="divide-y divide-soc-700/30">
        {error && (
          <div className="flex items-center gap-2 px-5 py-4">
            <AlertTriangle className="h-4 w-4 text-red-400/60" />
            <p className="text-xs text-red-400/70">{error}</p>
          </div>
        )}

        {!error && items.length === 0 && !loading && (
          <div className="flex flex-col items-center gap-2 px-5 py-8">
            <Activity className="h-6 w-6 text-soc-600" />
            <p className="text-xs text-soc-500">No activity yet</p>
          </div>
        )}

        {items.map((item, idx) => {
          const sourceConfig = getSourceConfig(item.source_type);
          const SourceIcon = sourceConfig.icon;
          const isLast = idx === items.length - 1;

          return (
            <div
              key={`${item.source_type}-${item.id}`}
              className="group relative px-5 py-3 transition-colors hover:bg-soc-700/10"
            >
              <div className="flex gap-3">
                {/* Timeline dot + connector */}
                <div className="flex flex-col items-center">
                  <div
                    className={`flex h-7 w-7 items-center justify-center rounded-full border border-soc-700/40 bg-soc-800 ${sourceConfig.color}`}
                  >
                    <SourceIcon className="h-3.5 w-3.5" />
                  </div>
                  {!isLast && (
                    <div className="mt-1 w-px flex-1 bg-soc-700/30" />
                  )}
                </div>

                {/* Item content */}
                <div className="min-w-0 flex-1 pb-4">
                  <div className="flex items-center gap-2">
                    <span
                      className={`text-[11px] font-medium uppercase tracking-wider ${sourceConfig.color}`}
                    >
                      {item.source_type === "timeline_event"
                        ? getEventLabel(item.event_type)
                        : sourceConfig.label}
                    </span>
                    {item.actor_display_name && (
                      <span className="text-[10px] text-soc-500">
                        by {item.actor_display_name}
                      </span>
                    )}
                    <span className="ml-auto text-[10px] text-soc-600">
                      {formatTimeAgo(item.created_at)}
                    </span>
                  </div>
                  <p className="mt-1 text-xs font-medium text-soc-200">
                    {item.title}
                  </p>
                  {item.description && (
                    <p className="mt-0.5 text-xs text-soc-400 line-clamp-3">
                      {item.description}
                    </p>
                  )}
                  {item.source_type === "attachment" && item.metadata && (
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {(item.metadata.filename as string) && (
                        <span className="rounded bg-soc-700/40 px-1.5 py-0.5 text-[9px] text-soc-500">
                          {item.metadata.filename as string}
                        </span>
                      )}
                      {(item.metadata.content_type as string) && (
                        <span className="rounded bg-soc-700/40 px-1.5 py-0.5 text-[9px] text-soc-500">
                          {item.metadata.content_type as string}
                        </span>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}

        {/* Infinite scroll trigger */}
        <div ref={loaderRef} className="px-5 py-3 text-center">
          {loadingMore && (
            <div className="flex items-center justify-center gap-2">
              <Loader2 className="h-4 w-4 animate-spin text-soc-400" />
              <span className="text-xs text-soc-400">Loading more...</span>
            </div>
          )}
          {!hasMore && items.length > 0 && !loading && (
            <p className="text-xs text-soc-500">
              All activity loaded ({items.length}/{total})
            </p>
          )}
          {hasMore && !loadingMore && (
            <button
              onClick={() => fetchActivity(false)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-soc-700/50 px-4 py-1.5 text-xs text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200"
            >
              <RefreshCw className="h-3 w-3" />
              Load more ({items.length}/{total})
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Time formatting helper ──────────────────────────────────────────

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
  const diffDays = Math.floor(diffHr / 24);
  if (diffDays < 7) return `${diffDays}d ago`;
  return new Date(dateStr).toLocaleDateString();
}
