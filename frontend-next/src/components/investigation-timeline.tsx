"use client";

import { useState, useEffect, useCallback } from "react";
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
} from "lucide-react";
import type { TimelineEvent } from "@/types";
import { getTimeline } from "@/lib/api";

// ── Event type configuration ─────────────────────────────────────────

interface EventTypeConfig {
  icon: React.FC<{ className?: string }>;
  color: string;
  label: string;
}

const EVENT_TYPE_CONFIG: Record<string, EventTypeConfig> = {
  "incident.created": {
    icon: Shield,
    color: "text-blue-400",
    label: "Created",
  },
  "incident.assigned": {
    icon: User,
    color: "text-purple-400",
    label: "Assigned",
  },
  "incident.reassigned": {
    icon: User,
    color: "text-purple-400",
    label: "Reassigned",
  },
  "incident.status_changed": {
    icon: Activity,
    color: "text-amber-400",
    label: "Status Changed",
  },
  "incident.escalated": {
    icon: ArrowUpRight,
    color: "text-red-400",
    label: "Escalated",
  },
  "incident.closed": {
    icon: X,
    color: "text-green-400",
    label: "Closed",
  },
  "comment.created": {
    icon: MessageSquare,
    color: "text-cyan-400",
    label: "Comment",
  },
  "comment.edited": {
    icon: MessageSquare,
    color: "text-cyan-400",
    label: "Comment Edited",
  },
  "attachment.uploaded": {
    icon: Paperclip,
    color: "text-orange-400",
    label: "Attachment",
  },
};

function getEventConfig(eventType: string): EventTypeConfig {
  return (
    EVENT_TYPE_CONFIG[eventType] ?? {
      icon: Clock,
      color: "text-soc-400",
      label: eventType,
    }
  );
}

// ── Event type filter options ───────────────────────────────────────

const FILTER_OPTIONS = [
  { value: "incident.created", label: "Created" },
  { value: "incident.assigned", label: "Assigned" },
  { value: "incident.reassigned", label: "Reassigned" },
  { value: "incident.status_changed", label: "Status Change" },
  { value: "incident.escalated", label: "Escalated" },
  { value: "incident.closed", label: "Closed" },
  { value: "comment.created", label: "Comments" },
  { value: "comment.edited", label: "Edited Comments" },
  { value: "attachment.uploaded", label: "Attachments" },
];

// ── Component ───────────────────────────────────────────────────────

interface InvestigationTimelineProps {
  incidentId: string;
  refreshKey?: number;
}

export default function InvestigationTimeline({
  incidentId,
  refreshKey = 0,
}: InvestigationTimelineProps) {
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  const [filterTypes, setFilterTypes] = useState<string[]>([]);
  const [showFilters, setShowFilters] = useState(false);
  const limit = 20;

  const fetchEvents = useCallback(
    async (resetOffset = false) => {
      setLoading(true);
      setError(null);
      const currentOffset = resetOffset ? 0 : offset;
      try {
        const resp = await getTimeline(incidentId, {
          event_types: filterTypes.length > 0 ? filterTypes.join(",") : undefined,
          limit,
          offset: currentOffset,
        });
        if (resetOffset) {
          setEvents(resp.items);
        } else {
          setEvents((prev) => [...prev, ...resp.items]);
        }
        setTotal(resp.total);
        setOffset(currentOffset + resp.items.length);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load timeline");
      } finally {
        setLoading(false);
      }
    },
    [incidentId, offset, filterTypes],
  );

  // Fetch on mount and when refreshKey or filters change
  useEffect(() => {
    setEvents([]);
    setOffset(0);
    fetchEvents(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incidentId, refreshKey, filterTypes]);

  const handleLoadMore = () => {
    fetchEvents(false);
  };

  const toggleFilter = (type: string) => {
    setFilterTypes((prev) =>
      prev.includes(type) ? prev.filter((t) => t !== type) : [...prev, type],
    );
  };

  const hasMore = events.length < total;

  // ── Render ────────────────────────────────────────────────────────

  return (
    <div className="glass-panel rounded-xl overflow-hidden">
      {/* Header */}
      <div className="border-b border-soc-700/50 px-5 py-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Clock className="h-4 w-4 text-blue-400" />
            <h3 className="text-sm font-semibold text-soc-100">Timeline</h3>
            <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs text-soc-400">
              {total}
            </span>
          </div>
          <button
            onClick={() => setShowFilters(!showFilters)}
            className={`rounded-lg border p-1.5 transition-colors ${
              filterTypes.length > 0
                ? "border-blue-500/40 bg-blue-500/10 text-blue-400"
                : "border-soc-700/50 text-soc-500 hover:border-soc-600 hover:text-soc-300"
            }`}
            title="Filter by event type"
          >
            <Filter className="h-3.5 w-3.5" />
          </button>
        </div>

        {/* Filter chips */}
        {showFilters && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {FILTER_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                onClick={() => toggleFilter(opt.value)}
                className={`rounded-full border px-2.5 py-0.5 text-[10px] font-medium transition-colors ${
                  filterTypes.includes(opt.value)
                    ? "border-blue-500/40 bg-blue-500/15 text-blue-400"
                    : "border-soc-700/50 text-soc-400 hover:border-soc-600 hover:text-soc-300"
                }`}
              >
                {opt.label}
              </button>
            ))}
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

      {/* Event list */}
      <div className="divide-y divide-soc-700/30">
        {error && (
          <div className="flex items-center gap-2 px-5 py-4">
            <AlertTriangle className="h-4 w-4 text-red-400/60" />
            <p className="text-xs text-red-400/70">{error}</p>
          </div>
        )}

        {!error && events.length === 0 && !loading && (
          <div className="flex flex-col items-center gap-2 px-5 py-8">
            <Clock className="h-6 w-6 text-soc-600" />
            <p className="text-xs text-soc-500">No timeline events yet</p>
          </div>
        )}

        {events.map((event, idx) => {
          const config = getEventConfig(event.event_type);
          const EventIcon = config.icon;
          const isLast = idx === events.length - 1;

          return (
            <div key={event.id} className="group relative px-5 py-3 transition-colors hover:bg-soc-700/10">
              <div className="flex gap-3">
                {/* Timeline dot + connector */}
                <div className="flex flex-col items-center">
                  <div className={`flex h-7 w-7 items-center justify-center rounded-full border border-soc-700/40 bg-soc-800 ${config.color}`}>
                    <EventIcon className="h-3.5 w-3.5" />
                  </div>
                  {!isLast && (
                    <div className="mt-1 w-px flex-1 bg-soc-700/30" />
                  )}
                </div>

                {/* Event content */}
                <div className="min-w-0 flex-1 pb-4">
                  <div className="flex items-center gap-2">
                    <span className={`text-[11px] font-medium uppercase tracking-wider ${config.color}`}>
                      {config.label}
                    </span>
                    {event.actor_display_name && (
                      <span className="text-[10px] text-soc-500">
                        by {event.actor_display_name}
                      </span>
                    )}
                    <span className="ml-auto text-[10px] text-soc-600">
                      {formatTimeAgo(event.created_at)}
                    </span>
                  </div>
                  <p className="mt-1 text-xs font-medium text-soc-200">
                    {event.title}
                  </p>
                  {event.description && (
                    <p className="mt-0.5 text-xs text-soc-400 line-clamp-2">
                      {event.description}
                    </p>
                  )}
                  {event.metadata && Object.keys(event.metadata).length > 0 && (
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {Object.entries(event.metadata).slice(0, 4).map(([key, val]) => (
                        <span
                          key={key}
                          className="rounded bg-soc-700/40 px-1.5 py-0.5 text-[9px] text-soc-500"
                        >
                          {key}: {typeof val === "string" && val.length > 20
                            ? `${val.slice(0, 20)}...`
                            : String(val)}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}

        {/* Load more */}
        {hasMore && (
          <div className="px-5 py-3 text-center">
            <button
              onClick={handleLoadMore}
              disabled={loading}
              className="rounded-lg border border-soc-700/50 px-4 py-1.5 text-xs text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200 disabled:opacity-50"
            >
              {loading ? "Loading..." : `Load more (${events.length}/${total})`}
            </button>
          </div>
        )}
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
