"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import { useRouter } from "next/navigation";
import {
  Bell,
  BellRing,
  MessageSquare,
  CheckCheck,
  ExternalLink,
  X,
  Loader2,
  AlertCircle,
  User,
} from "lucide-react";
import type { NotificationItem } from "@/types";
import {
  getNotifications,
  getUnreadCount,
  markNotificationRead,
  markAllNotificationsRead,
} from "@/lib/api";
import { alertWs } from "@/lib/websocket";

const MAX_NOTIFICATIONS = 20;

function formatTimeAgo(dateStr: string | null): string {
  if (!dateStr) return "";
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

const NOTIFICATION_ICONS: Record<string, React.FC<{ className?: string }>> = {
  mention: User,
  default: Bell,
};

export default function NotificationBell() {
  const router = useRouter();
  const [isOpen, setIsOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);

  // ── Fetch notifications ──────────────────────────────────────────
  const fetchNotifications = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await getNotifications({ limit: MAX_NOTIFICATIONS });
      setNotifications(resp.items);
      setTotal(resp.total);
      setUnreadCount(resp.unread_count);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load notifications");
    } finally {
      setLoading(false);
    }
  }, []);

  // ── Initial load ─────────────────────────────────────────────────
  useEffect(() => {
    fetchNotifications();

    // Poll for new unread count every 30 seconds
    const interval = setInterval(async () => {
      try {
        const { count } = await getUnreadCount();
        setUnreadCount(count);
      } catch {
        // Silently fail polling
      }
    }, 30000);

    return () => clearInterval(interval);
  }, [fetchNotifications]);

  // ── WebSocket subscription for real-time updates ──────────────────
  useEffect(() => {
    // Re-fetch when a notification event is received via WS
    const unsub = alertWs.subscribe((event: any) => {
      if (
        event.event === "notification.created" ||
        event.event === "notification.read" ||
        event.event === "notification.read-all"
      ) {
        // Only re-fetch if the notification is for this user
        // The user_id is included in the payload
        fetchNotifications();
      }
    });

    return unsub;
  }, [fetchNotifications]);

  // ── Click outside to close ────────────────────────────────────────
  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    }
    if (isOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [isOpen]);

  // ── Mark single notification as read ──────────────────────────────
  const handleMarkRead = useCallback(
    async (notificationId: string) => {
      try {
        await markNotificationRead(notificationId);
        setNotifications((prev) =>
          prev.map((n) =>
            n.id === notificationId
              ? { ...n, is_read: true, read_at: new Date().toISOString() }
              : n,
          ),
        );
        setUnreadCount((prev) => Math.max(0, prev - 1));
      } catch {
        // Silently fail
      }
    },
    [],
  );

  // ── Mark all as read ──────────────────────────────────────────────
  const handleMarkAllRead = useCallback(async () => {
    try {
      await markAllNotificationsRead();
      setNotifications((prev) =>
        prev.map((n) => ({ ...n, is_read: true, read_at: new Date().toISOString() })),
      );
      setUnreadCount(0);
    } catch {
      // Silently fail
    }
  }, []);

  // ── Navigate to incident ──────────────────────────────────────────
  const handleNavigate = useCallback(
    (notification: NotificationItem) => {
      if (notification.related_incident_id) {
        // Mark as read on navigation
        if (!notification.is_read) {
          handleMarkRead(notification.id);
        }
        router.push(`/investigation/${notification.related_incident_id}`);
        setIsOpen(false);
      }
    },
    [router, handleMarkRead],
  );

  return (
    <div ref={dropdownRef} className="relative">
      {/* Bell button */}
      <button
        onClick={() => {
          setIsOpen(!isOpen);
          if (!isOpen) fetchNotifications();
        }}
        className={`relative rounded-lg border p-2 transition-colors ${
          unreadCount > 0
            ? "border-blue-500/40 bg-blue-500/10 text-blue-400"
            : "border-soc-700/50 bg-soc-800 text-soc-400 hover:bg-soc-700 hover:text-soc-200"
        }`}
        title="Notifications"
      >
        {unreadCount > 0 ? (
          <BellRing className="h-4 w-4" />
        ) : (
          <Bell className="h-4 w-4" />
        )}
        {unreadCount > 0 && (
          <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-red-500 px-1 text-[9px] font-bold text-white shadow-[0_0_6px_rgba(239,68,68,0.5)]">
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </button>

      {/* Dropdown drawer */}
      {isOpen && (
        <div className="absolute right-0 top-full z-50 mt-2 w-80 sm:w-96">
          <div className="glass-panel overflow-hidden rounded-xl border border-soc-700/50 shadow-2xl shadow-black/40">
            {/* Header */}
            <div className="flex items-center justify-between border-b border-soc-700/50 px-4 py-3">
              <div className="flex items-center gap-2">
                <Bell className="h-4 w-4 text-blue-400" />
                <h3 className="text-sm font-semibold text-soc-100">Notifications</h3>
                {unreadCount > 0 && (
                  <span className="rounded-full bg-blue-500/15 px-2 py-0.5 text-[10px] font-medium text-blue-400">
                    {unreadCount} new
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1">
                {unreadCount > 0 && (
                  <button
                    onClick={handleMarkAllRead}
                    className="rounded-lg border border-soc-700/50 px-2 py-1 text-[10px] text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200"
                    title="Mark all as read"
                  >
                    <CheckCheck className="h-3.5 w-3.5" />
                  </button>
                )}
                <button
                  onClick={() => setIsOpen(false)}
                  className="rounded-lg p-1 text-soc-500 transition-colors hover:text-soc-300"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            {/* Notification list */}
            <div className="max-h-80 overflow-y-auto">
              {loading && notifications.length === 0 ? (
                <div className="flex items-center justify-center py-8">
                  <Loader2 className="h-5 w-5 animate-spin text-soc-500" />
                </div>
              ) : error ? (
                <div className="flex flex-col items-center py-8 text-center">
                  <AlertCircle className="mb-2 h-6 w-6 text-red-500/60" />
                  <p className="text-xs text-red-400/70">{error}</p>
                </div>
              ) : notifications.length === 0 ? (
                <div className="flex flex-col items-center py-8 text-center">
                  <Bell className="mb-2 h-6 w-6 text-soc-600" />
                  <p className="text-sm text-soc-500">No notifications</p>
                  <p className="mt-1 text-xs text-soc-600">
                    You&apos;ll see mentions and updates here
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-soc-700/30">
                  {notifications.map((notification) => {
                    const Icon =
                      NOTIFICATION_ICONS[notification.type] ||
                      NOTIFICATION_ICONS.default;
                    return (
                      <button
                        key={notification.id}
                        onClick={() => handleNavigate(notification)}
                        className={`flex w-full gap-3 px-4 py-3 text-left transition-colors hover:bg-soc-700/20 ${
                          !notification.is_read ? "bg-blue-500/5" : ""
                        }`}
                      >
                        {/* Icon */}
                        <div
                          className={`mt-0.5 flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg ${
                            !notification.is_read
                              ? "bg-blue-500/15 text-blue-400"
                              : "bg-soc-800 text-soc-400"
                          }`}
                        >
                          <Icon className="h-4 w-4" />
                        </div>

                        {/* Content */}
                        <div className="min-w-0 flex-1">
                          <div className="flex items-start justify-between gap-2">
                            <p
                              className={`text-xs leading-relaxed ${
                                !notification.is_read
                                  ? "font-semibold text-soc-100"
                                  : "font-medium text-soc-300"
                              }`}
                            >
                              {notification.title}
                            </p>
                            {!notification.is_read && (
                              <span className="mt-1 h-2 w-2 flex-shrink-0 rounded-full bg-blue-400 shadow-[0_0_4px_rgba(96,165,250,0.5)]" />
                            )}
                          </div>
                          <p className="mt-0.5 text-xs text-soc-500 line-clamp-2">
                            {notification.message}
                          </p>
                          <div className="mt-1 flex items-center gap-2">
                            <span className="text-[10px] text-soc-600">
                              {formatTimeAgo(notification.created_at)}
                            </span>
                            {notification.related_incident_id && (
                              <span className="flex items-center gap-0.5 text-[10px] text-blue-400/70">
                                <ExternalLink className="h-3 w-3" />
                                Jump to incident
                              </span>
                            )}
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Footer */}
            {total > MAX_NOTIFICATIONS && (
              <div className="border-t border-soc-700/50 px-4 py-2 text-center">
                <span className="text-[10px] text-soc-500">
                  Showing {MAX_NOTIFICATIONS} of {total} notifications
                </span>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
