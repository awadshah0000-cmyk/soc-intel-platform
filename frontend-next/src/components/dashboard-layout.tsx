"use client";

import type { ReactNode } from "react";
import { useState } from "react";
import {
  Shield,
  Bell,
  Activity,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";

interface DashboardLayoutProps {
  children: ReactNode;
  sidebarContent: ReactNode;
  wsConnected: boolean;
  wsEventCount: number;
}

export default function DashboardLayout({
  children,
  sidebarContent,
  wsConnected,
  wsEventCount,
}: DashboardLayoutProps) {
  const [sidebarOpen, setSidebarOpen] = useState(true);

  return (
    <div className="relative flex h-screen overflow-hidden">
      {/* Collapsible AI Summary Sidebar */}
      <aside
        className={`flex-shrink-0 border-r border-soc-700/50 transition-all duration-300 ease-in-out ${
          sidebarOpen ? "w-80" : "w-0 overflow-hidden"
        }`}
      >
        <div className="h-full w-80 overflow-y-auto">{sidebarContent}</div>
      </aside>

      {/* Sidebar toggle button — sits at the seam between sidebar and content */}
      <button
        onClick={() => setSidebarOpen(!sidebarOpen)}
        className={`absolute top-1/2 z-20 -translate-y-1/2 rounded-r-lg border border-l-0 border-soc-700/50 bg-soc-800 p-1.5 text-soc-400 transition-all duration-300 hover:bg-soc-700 hover:text-soc-200 ${
          sidebarOpen ? "left-80" : "left-0"
        }`}
        aria-label={sidebarOpen ? "Collapse sidebar" : "Expand sidebar"}
      >
        {sidebarOpen ? (
          <ChevronLeft className="h-4 w-4" />
        ) : (
          <ChevronRight className="h-4 w-4" />
        )}
      </button>

      {/* Main content area */}
      <div className="flex flex-1 flex-col overflow-hidden">
        {/* Header */}
        <header className="glass-panel flex-shrink-0 border-b border-soc-700/50 px-6 py-3">
          <div className="flex items-center justify-between">
            {/* Left: branding */}
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-blue-600 to-indigo-600 shadow-lg shadow-blue-600/20">
                <Shield className="h-5 w-5 text-white" />
              </div>
              <div>
                <h1 className="text-sm font-semibold text-soc-100">
                  SOC Intel Platform
                </h1>
                <p className="text-xs text-soc-400">Command Center</p>
              </div>
            </div>

            {/* Center: live indicator */}
            <div className="hidden items-center gap-6 md:flex">
              <div className="flex items-center gap-2">
                <span
                  className={`inline-block h-2 w-2 rounded-full ${
                    wsConnected
                      ? "bg-emerald-400 shadow-[0_0_6px_rgba(52,211,153,0.5)]"
                      : "bg-red-500"
                  }`}
                />
                <span className="text-xs text-soc-400">
                  {wsConnected ? "Live" : "Disconnected"}
                </span>
              </div>
              <div className="text-xs text-soc-400">
                <span className="font-medium text-soc-300">{wsEventCount}</span> events
                today
              </div>
              <div className="flex items-center gap-1 text-xs text-soc-400">
                <Activity className="h-3.5 w-3.5" />
                <span>All systems nominal</span>
              </div>
            </div>

            {/* Right: actions */}
            <div className="flex items-center gap-2">
              <button className="relative rounded-lg border border-soc-700/50 bg-soc-800 p-2 text-soc-400 transition-colors hover:bg-soc-700 hover:text-soc-200">
                <Bell className="h-4 w-4" />
                <span className="absolute -right-0.5 -top-0.5 flex h-4 w-4 items-center justify-center rounded-full bg-severity-critical text-[10px] font-bold text-white">
                  3
                </span>
              </button>
              <div className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-blue-500 to-indigo-500 text-xs font-semibold text-white">
                OP
              </div>
            </div>
          </div>
        </header>

        {/* Scrollable content */}
        <main className="flex-1 overflow-y-auto p-6">{children}</main>
      </div>
    </div>
  );
}
