"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import {
  User,
  UserPlus,
  UserCheck,
  Flag,
  AlertTriangle,
  Eye,
  CircleOff,
  ChevronDown,
  Check,
  Loader2,
  Shield,
  ArrowUpRight,
  X,
} from "lucide-react";
import type { UserListItem, IncidentStatus, IncidentDetail } from "@/types";
import { useAuth } from "@/lib/auth-context";
import {
  listUsers,
  claimIncident,
  assignIncident,
  updateIncidentStatus,
  recordAction,
} from "@/lib/api";

interface WorkspaceToolbarProps {
  incident: IncidentDetail;
  onIncidentUpdated: (incident: IncidentDetail) => void;
}

const STATUS_OPTIONS: { value: IncidentStatus; label: string; icon: React.FC<{ className?: string }>; color: string }[] = [
  { value: "open", label: "Open", icon: Flag, color: "text-blue-400" },
  { value: "under_investigation", label: "Investigating", icon: Eye, color: "text-purple-400" },
  { value: "escalated", label: "Escalated", icon: ArrowUpRight, color: "text-red-400" },
  { value: "closed", label: "Closed", icon: CircleOff, color: "text-green-400" },
];

const STATUS_BADGE: Record<string, string> = {
  open: "border-blue-500/30 bg-blue-500/10 text-blue-400",
  under_investigation: "border-purple-500/30 bg-purple-500/10 text-purple-400",
  escalated: "border-red-500/30 bg-red-500/10 text-red-400",
  closed: "border-green-500/30 bg-green-500/10 text-green-400",
};

const STATUS_LABELS: Record<string, string> = {
  open: "Open",
  under_investigation: "Investigating",
  escalated: "Escalated",
  closed: "Closed",
};

export default function WorkspaceToolbar({ incident, onIncidentUpdated }: WorkspaceToolbarProps) {
  const { user } = useAuth();
  const [users, setUsers] = useState<UserListItem[]>([]);
  const [showAssignDropdown, setShowAssignDropdown] = useState(false);
  const [showStatusDropdown, setShowStatusDropdown] = useState(false);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const assignRef = useRef<HTMLDivElement>(null);
  const statusRef = useRef<HTMLDivElement>(null);

  // Load users for assignment dropdown
  useEffect(() => {
    if (showAssignDropdown && users.length === 0) {
      listUsers().then(setUsers).catch(() => {});
    }
  }, [showAssignDropdown, users.length]);

  // Click outside handlers
  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (assignRef.current && !assignRef.current.contains(e.target as Node)) {
        setShowAssignDropdown(false);
      }
      if (statusRef.current && !statusRef.current.contains(e.target as Node)) {
        setShowStatusDropdown(false);
      }
    }
    if (showAssignDropdown || showStatusDropdown) {
      document.addEventListener("mousedown", handleClick);
    }
    return () => document.removeEventListener("mousedown", handleClick);
  }, [showAssignDropdown, showStatusDropdown]);

  const handleClaim = useCallback(async () => {
    if (!user) return;
    setActionLoading("claim");
    try {
      await claimIncident(incident.id);
      // Refresh the investigation data
      const { getInvestigation } = await import("@/lib/api");
      const updated = await getInvestigation(incident.id);
      onIncidentUpdated(updated);
    } catch {
      // silently fail
    } finally {
      setActionLoading(null);
    }
  }, [incident.id, user, onIncidentUpdated]);

  const handleAssign = useCallback(async (userId: string) => {
    setActionLoading("assign");
    try {
      await assignIncident(incident.id, userId);
      const { getInvestigation } = await import("@/lib/api");
      const updated = await getInvestigation(incident.id);
      onIncidentUpdated(updated);
      setShowAssignDropdown(false);
    } catch {
      // silently fail
    } finally {
      setActionLoading(null);
    }
  }, [incident.id, onIncidentUpdated]);

  const handleStatusChange = useCallback(async (newStatus: string) => {
    setActionLoading("status");
    try {
      await updateIncidentStatus(incident.id, newStatus);
      const { getInvestigation } = await import("@/lib/api");
      const updated = await getInvestigation(incident.id);
      onIncidentUpdated(updated);
      setShowStatusDropdown(false);
    } catch {
      // silently fail
    } finally {
      setActionLoading(null);
    }
  }, [incident.id, onIncidentUpdated]);

  const handleQuickAction = useCallback(async (action: string) => {
    if (!user) return;
    setActionLoading(action);
    try {
      await recordAction(incident.id, action, user.id, `Quick ${action}`);
      const { getInvestigation } = await import("@/lib/api");
      const updated = await getInvestigation(incident.id);
      onIncidentUpdated(updated);
    } catch {
      // silently fail
    } finally {
      setActionLoading(null);
    }
  }, [incident.id, user, onIncidentUpdated]);

  const isLoading = (key: string) => actionLoading === key;

  return (
    <div className="flex flex-wrap items-center gap-3">
      {/* ── Assignee section ──────────────────────────────────────── */}
      <div ref={assignRef} className="relative">
        <button
          onClick={() => setShowAssignDropdown(!showAssignDropdown)}
          className="inline-flex items-center gap-2 rounded-lg border border-soc-700/50 px-3 py-1.5 text-xs text-soc-300 transition-colors hover:border-soc-600 hover:text-soc-100"
        >
          {incident.assigned_to ? (
            <>
              <UserCheck className="h-3.5 w-3.5 text-blue-400" />
              <span>{incident.assigned_to.display_name || incident.assigned_to.email}</span>
            </>
          ) : (
            <>
              <UserPlus className="h-3.5 w-3.5 text-amber-400" />
              <span>Unassigned</span>
            </>
          )}
          <ChevronDown className="h-3 w-3 text-soc-500" />
        </button>

        {showAssignDropdown && (
          <div className="absolute left-0 top-full z-50 mt-1 w-56">
            <div className="glass-panel rounded-xl border border-soc-700/50 py-1 shadow-2xl shadow-black/40">
              {/* Claim option */}
              {user && incident.assigned_to?.id !== user.id && (
                <button
                  onClick={handleClaim}
                  disabled={isLoading("claim")}
                  className="flex w-full items-center gap-2 px-3 py-2 text-xs text-soc-300 transition-colors hover:bg-soc-700/30 disabled:opacity-50"
                >
                  {isLoading("claim") ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <UserPlus className="h-3.5 w-3.5 text-blue-400" />
                  )}
                  Claim for myself
                </button>
              )}
              <div className="border-t border-soc-700/30 my-1" />
              {users.map((u) => (
                <button
                  key={u.id}
                  onClick={() => handleAssign(u.id)}
                  disabled={isLoading("assign")}
                  className={`flex w-full items-center gap-2 px-3 py-2 text-xs transition-colors hover:bg-soc-700/30 disabled:opacity-50 ${
                    incident.assigned_to?.id === u.id
                      ? "text-blue-400"
                      : "text-soc-300"
                  }`}
                >
                  {incident.assigned_to?.id === u.id ? (
                    <Check className="h-3.5 w-3.5 flex-shrink-0" />
                  ) : (
                    <User className="h-3.5 w-3.5 flex-shrink-0 text-soc-500" />
                  )}
                  <div className="text-left min-w-0">
                    <p className="truncate">{u.display_name || u.email}</p>
                    <p className="text-[10px] text-soc-500 capitalize">{u.role}</p>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* ── Status section ────────────────────────────────────────── */}
      <div ref={statusRef} className="relative">
        <button
          onClick={() => setShowStatusDropdown(!showStatusDropdown)}
          className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${STATUS_BADGE[incident.status] || "border-soc-700/50 text-soc-400"}`}
        >
          {isLoading("status") ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Flag className="h-3.5 w-3.5" />
          )}
          <span>{STATUS_LABELS[incident.status] || incident.status}</span>
          <ChevronDown className="h-3 w-3 opacity-60" />
        </button>

        {showStatusDropdown && (
          <div className="absolute left-0 top-full z-50 mt-1 w-48">
            <div className="glass-panel rounded-xl border border-soc-700/50 py-1 shadow-2xl shadow-black/40">
              {STATUS_OPTIONS.filter((opt) => opt.value !== incident.status).map((opt) => {
                const Icon = opt.icon;
                return (
                  <button
                    key={opt.value}
                    onClick={() => handleStatusChange(opt.value)}
                    disabled={isLoading("status")}
                    className="flex w-full items-center gap-2 px-3 py-2 text-xs text-soc-300 transition-colors hover:bg-soc-700/30 disabled:opacity-50"
                  >
                    <Icon className={`h-3.5 w-3.5 ${opt.color}`} />
                    {opt.label}
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* ── Spacer ────────────────────────────────────────────────── */}
      <div className="hidden sm:block w-px h-6 bg-soc-700/40" />

      {/* ── Quick actions ─────────────────────────────────────────── */}
      <div className="flex items-center gap-1.5">
        {/* Investigate */}
        {incident.status !== "under_investigation" && (
          <button
            onClick={() => handleQuickAction("investigate")}
            disabled={isLoading("investigate")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-purple-500/20 px-3 py-1.5 text-xs font-medium text-purple-400 transition-colors hover:bg-purple-500/10 hover:border-purple-500/40 disabled:opacity-50"
          >
            {isLoading("investigate") ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Eye className="h-3.5 w-3.5" />
            )}
            Investigate
          </button>
        )}

        {/* Escalate */}
        {incident.status !== "escalated" && (
          <button
            onClick={() => handleQuickAction("escalate")}
            disabled={isLoading("escalate")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-red-500/20 px-3 py-1.5 text-xs font-medium text-red-400 transition-colors hover:bg-red-500/10 hover:border-red-500/40 disabled:opacity-50"
          >
            {isLoading("escalate") ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <AlertTriangle className="h-3.5 w-3.5" />
            )}
            Escalate
          </button>
        )}

        {/* Dismiss/Close */}
        {incident.status !== "closed" && (
          <button
            onClick={() => handleQuickAction("dismiss")}
            disabled={isLoading("dismiss")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-green-500/20 px-3 py-1.5 text-xs font-medium text-green-400 transition-colors hover:bg-green-500/10 hover:border-green-500/40 disabled:opacity-50"
          >
            {isLoading("dismiss") ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <CircleOff className="h-3.5 w-3.5" />
            )}
            Dismiss
          </button>
        )}
      </div>
    </div>
  );
}
