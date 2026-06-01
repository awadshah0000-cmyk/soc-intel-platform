"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  User,
  Shield,
  Mail,
  Save,
  AlertTriangle,
  CheckCircle2,
  Sparkles,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import { updateProfile } from "@/lib/api";
import { useTheme } from "@/lib/theme-context";

export default function SettingsPage() {
  const router = useRouter();
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();

  const [displayName, setDisplayName] = useState(user?.display_name || "");
  const [saving, setSaving] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(false);

    if (!displayName.trim()) {
      setError("Display name cannot be empty");
      return;
    }

    setSaving(true);
    try {
      await updateProfile({ display_name: displayName.trim() });
      setSuccess(true);
      // Refetch user via the auth context — we need to update it
      // Reload to pick up new display name from the API
      setTimeout(() => window.location.reload(), 1200);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to update profile",
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="min-h-screen">
      {/* Header */}
      <header className="glass-panel sticky top-0 z-20 border-b border-soc-700/50 px-6 py-3">
        <div className="mx-auto flex max-w-3xl items-center justify-between">
          <div className="flex items-center gap-3">
            <button
              onClick={() => router.push("/")}
              className="rounded-lg border border-soc-700/50 p-1.5 text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200"
            >
              <ArrowLeft className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2">
              <User className="h-5 w-5 text-blue-400" />
              <h1 className="text-sm font-semibold text-soc-100">
                User Settings
              </h1>
            </div>
          </div>
          <span className="rounded-full bg-soc-800/80 px-3 py-1 text-xs text-soc-400">
            {user?.role || "analyst"}
          </span>
        </div>
      </header>

      <div className="mx-auto max-w-3xl space-y-6 p-6">
        {/* Profile section */}
        <div className="glass-panel rounded-xl overflow-hidden">
          <div className="border-b border-soc-700/50 px-6 py-4">
            <div className="flex items-center gap-3">
              <div className="flex h-12 w-12 items-center justify-center rounded-full bg-gradient-to-br from-blue-500 to-indigo-500 text-sm font-bold text-white">
                {user?.display_name
                  ? user.display_name
                      .split(" ")
                      .map((n) => n[0])
                      .join("")
                      .toUpperCase()
                      .slice(0, 2)
                  : user?.email?.slice(0, 2).toUpperCase() || "OP"}
              </div>
              <div>
                <h2 className="text-sm font-semibold text-soc-100">
                  {user?.display_name || user?.email || "Analyst"}
                </h2>
                <p className="text-xs text-soc-400 capitalize">
                  {user?.role || "analyst"} ·{" "}
                  {user?.email || "No email on file"}
                </p>
              </div>
            </div>
          </div>

          <form onSubmit={handleSave} className="px-6 py-5 space-y-5">
            {/* Display Name */}
            <div>
              <label
                htmlFor="display-name"
                className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-soc-300"
              >
                <User className="h-3.5 w-3.5" />
                Display Name
              </label>
              <input
                id="display-name"
                type="text"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="Your display name"
                className="w-full rounded-lg border border-soc-700/50 bg-soc-800/60 px-3.5 py-2.5 text-sm text-soc-100 placeholder-soc-500 outline-none transition-all focus:border-blue-500/50 focus:ring-2 focus:ring-blue-500/15"
              />
              <p className="mt-1 text-[11px] text-soc-500">
                This name will appear in the header and across the platform.
              </p>
            </div>

            {/* Email (read-only) */}
            <div>
              <label className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-soc-300">
                <Mail className="h-3.5 w-3.5" />
                Email Address
              </label>
              <div className="w-full rounded-lg border border-soc-700/30 bg-soc-800/30 px-3.5 py-2.5 text-sm text-soc-400">
                {user?.email || "—"}
              </div>
              <p className="mt-1 text-[11px] text-soc-500">
                Email cannot be changed. Contact an administrator for email
                updates.
              </p>
            </div>

            {/* Role (read-only) */}
            <div>
              <label className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-soc-300">
                <Shield className="h-3.5 w-3.5" />
                Role
              </label>
              <div className="w-full rounded-lg border border-soc-700/30 bg-soc-800/30 px-3.5 py-2.5 text-sm text-soc-400 capitalize">
                {user?.role || "analyst"}
              </div>
              <p className="mt-1 text-[11px] text-soc-500">
                Your role determines available actions and permissions.
              </p>
            </div>

            {/* Success message */}
            {success && (
              <div className="flex items-start gap-2.5 rounded-lg border border-green-500/20 bg-green-500/5 p-3">
                <CheckCircle2 className="mt-0.5 h-4 w-4 flex-shrink-0 text-green-400" />
                <p className="text-xs text-green-300">
                  Profile updated successfully! Refreshing...
                </p>
              </div>
            )}

            {/* Error message */}
            {error && (
              <div className="flex items-start gap-2.5 rounded-lg border border-red-500/20 bg-red-500/5 p-3">
                <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0 text-red-400" />
                <p className="text-xs text-red-300">{error}</p>
              </div>
            )}

            {/* Save button */}
            <button
              type="submit"
              disabled={saving}
              className="flex items-center gap-2 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-blue-600/20 transition-all hover:from-blue-500 hover:to-indigo-500 hover:shadow-blue-600/30 focus:outline-none focus:ring-2 focus:ring-blue-500/40 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {saving ? (
                <>
                  <div className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
                  Saving...
                </>
              ) : (
                <>
                  <Save className="h-4 w-4" />
                  Save Changes
                </>
              )}
            </button>
          </form>
        </div>

        {/* Preferences section */}
        <div className="glass-panel rounded-xl overflow-hidden">
          <div className="border-b border-soc-700/50 px-6 py-4">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-amber-400" />
              <h2 className="text-sm font-semibold text-soc-100">
                Preferences
              </h2>
            </div>
          </div>
          <div className="px-6 py-5">
            {/* Theme toggle */}
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-soc-200">
                  Theme Preference
                </p>
                <p className="text-xs text-soc-400 mt-0.5">
                  Toggle between dark and light mode
                </p>
              </div>
              <button
                onClick={toggleTheme}
                className="flex items-center gap-2 rounded-lg border border-soc-700/50 bg-soc-800/60 px-4 py-2 text-xs font-medium text-soc-300 transition-all hover:border-soc-600 hover:text-soc-200"
              >
                {theme === "dark" ? (
                  <>
                    <span className="inline-block h-3 w-3 rounded-full bg-amber-400" />
                    Switch to Light
                  </>
                ) : (
                  <>
                    <span className="inline-block h-3 w-3 rounded-full bg-slate-700" />
                    Switch to Dark
                  </>
                )}
              </button>
            </div>
          </div>
        </div>

        {/* Account actions */}
        <div className="glass-panel rounded-xl overflow-hidden">
          <div className="border-b border-soc-700/50 px-6 py-4">
            <h2 className="text-sm font-semibold text-soc-100">
              Account Actions
            </h2>
          </div>
          <div className="px-6 py-5">
            <button
              onClick={() => {
                logout();
                router.push("/login");
              }}
              className="rounded-lg border border-red-500/20 bg-red-500/5 px-4 py-2 text-xs font-medium text-red-400 transition-colors hover:bg-red-500/15 hover:border-red-500/40"
            >
              Sign Out
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
