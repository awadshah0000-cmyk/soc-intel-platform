"use client";

import { useState, useEffect, useRef } from "react";
import { Radio, CircleOff, Bell, Zap, PinOff, Pin } from "lucide-react";
import type { WsAlertEvent, Severity } from "@/types";
import { alertWs } from "@/lib/websocket";

const SEVERITY_GLOW: Record<Severity, string> = {
  critical: "border-red-500/40 bg-red-500/5 shadow-[0_0_12px_rgba(239,68,68,0.15)]",
  high: "border-orange-500/40 bg-orange-500/5 shadow-[0_0_12px_rgba(249,115,22,0.12)]",
  medium: "border-yellow-500/30 bg-yellow-500/5",
  low: "border-green-500/30 bg-green-500/5",
};

const SEVERITY_LABEL: Record<Severity, string> = {
  critical: "text-red-400",
  high: "text-orange-400",
  medium: "text-yellow-400",
  low: "text-green-400",
};

const MAX_EVENTS = 50;

interface WebSocketStreamProps {
  onConnectedChange?: (connected: boolean) => void;
  onEventCount?: (count: number) => void;
}

export default function WebSocketStream({ onConnectedChange, onEventCount }: WebSocketStreamProps = {}) {
  const [events, setEvents] = useState<WsAlertEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    alertWs.connect();
    setConnected(alertWs.isConnected);
    onConnectedChange?.(alertWs.isConnected);

    const unsub = alertWs.subscribe((event) => {
      setEvents((prev) => [event, ...prev].slice(0, MAX_EVENTS));
      setConnected(true);
      onConnectedChange?.(true);
    });

    // Poll connection status
    const interval = setInterval(() => {
      const isConnected = alertWs.isConnected;
      setConnected(isConnected);
      onConnectedChange?.(isConnected);
    }, 3000);

    return () => {
      unsub();
      clearInterval(interval);
    };
  }, []);

  // Sync event count to parent
  useEffect(() => {
    onEventCount?.(events.length);
  }, [events.length, onEventCount]);

  // Auto-scroll to top when new events arrive (if enabled)
  useEffect(() => {
    if (autoScroll && listRef.current && events.length > 0) {
      listRef.current.scrollTop = 0;
    }
  }, [events.length, autoScroll]);

  const handleReconnect = () => {
    alertWs.disconnect();
    setTimeout(() => alertWs.connect(), 500);
  };

  return (
    <div className="glass-panel rounded-xl overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-soc-700/50 px-5 py-3">
        <div className="flex items-center gap-2">
          <Radio className="h-4 w-4 text-emerald-400" />
          <h2 className="text-sm font-semibold text-soc-100">
            Alert Stream
          </h2>
          <div className="flex items-center gap-1.5 rounded-full bg-soc-800/80 px-2 py-0.5">
            <span
              className={`inline-block h-1.5 w-1.5 rounded-full ${
                connected ? "bg-emerald-400 shadow-[0_0_4px_rgba(52,211,153,0.6)]" : "bg-red-500"
              }`}
            />
            <span className="text-[10px] font-medium text-soc-400">
              {connected ? "CONNECTED" : "DISCONNECTED"}
            </span>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          {/* Auto-scroll toggle */}
          <button
            onClick={() => setAutoScroll((prev) => !prev)}
            className={`rounded-lg border p-1.5 transition-colors ${
              autoScroll
                ? "border-blue-500/40 bg-blue-500/10 text-blue-400"
                : "border-soc-700/50 text-soc-500 hover:border-soc-600 hover:text-soc-300"
            }`}
            title={autoScroll ? "Auto-scroll enabled — click to disable" : "Auto-scroll disabled — click to enable"}
          >
            {autoScroll ? <Pin className="h-3.5 w-3.5" /> : <PinOff className="h-3.5 w-3.5" />}
          </button>

          <span className="text-xs text-soc-500">
            {events.length} events
          </span>
          {!connected && (
            <button
              onClick={handleReconnect}
              className="rounded-lg border border-soc-700/50 px-2.5 py-1 text-xs text-soc-400 transition-colors hover:border-soc-600 hover:text-soc-200"
            >
              Reconnect
            </button>
          )}
        </div>
      </div>

      {/* Event list */}
      <div
        ref={listRef}
        className="h-64 overflow-y-auto overscroll-contain"
      >
        {events.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-center">
            {connected ? (
              <>
                <Zap className="mb-2 h-6 w-6 text-soc-600" />
                <p className="text-sm text-soc-500">Waiting for alerts...</p>
                <p className="text-xs text-soc-600 mt-1">
                  Real-time events will appear here
                </p>
              </>
            ) : (
              <>
                <CircleOff className="mb-2 h-6 w-6 text-soc-600" />
                <p className="text-sm text-soc-500">Not connected</p>
                <button
                  onClick={handleReconnect}
                  className="mt-2 text-xs text-blue-400 hover:text-blue-300"
                >
                  Connect to stream
                </button>
              </>
            )}
          </div>
        ) : (
          <div className="divide-y divide-soc-700/30">
            {events.map((evt, idx) => {
              const payload = evt.payload;
              const sev = (payload.severity as string) as Severity;
              const sourceStr = String(payload.source ?? "");
              const alertIdStr = String(payload.alert_id ?? idx);
              const isNew = Boolean(payload.is_new_incident);
              const scoreStr = String(payload.priority_score ?? "—");
              const entityCountStr = String(payload.entity_count ?? "0");
              const time = evt.timestamp
                ? new Date(evt.timestamp).toLocaleTimeString("en-US", {
                    hour: "2-digit",
                    minute: "2-digit",
                    second: "2-digit",
                  })
                : "—";

              return (
                <div
                  key={`${alertIdStr}-${idx}`}
                  className={`animate-slide-in-up px-5 py-2.5 ${
                    SEVERITY_GLOW[sev] || "border-soc-700/30"
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-2.5 min-w-0 flex-1">
                      <Bell className="mt-0.5 h-3.5 w-3.5 flex-shrink-0 text-soc-500" />
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span
                            className={`text-xs font-semibold uppercase ${
                              SEVERITY_LABEL[sev] || "text-soc-400"
                            }`}
                          >
                            {sev}
                          </span>
                          <span className="truncate text-xs text-soc-300">
                            {sourceStr}
                          </span>
                          {isNew && (
                            <span className="flex-shrink-0 rounded bg-blue-500/15 px-1.5 py-0.5 text-[10px] font-medium text-blue-400">
                              NEW
                            </span>
                          )}
                        </div>
                        <p className="mt-0.5 text-xs text-soc-400 truncate">
                          {evt.event.replace(".", " · ")}
                        </p>
                        <div className="mt-1 flex flex-wrap gap-1.5">
                          <span className="inline-flex items-center gap-1 rounded bg-soc-800/60 px-1.5 py-0.5 text-[10px] text-soc-500">
                            Score: {scoreStr}
                          </span>
                          <span className="inline-flex items-center gap-1 rounded bg-soc-800/60 px-1.5 py-0.5 text-[10px] text-soc-500">
                            Entities: {entityCountStr}
                          </span>
                        </div>
                      </div>
                    </div>
                    <span className="flex-shrink-0 text-[10px] text-soc-600 tabular-nums">
                      {time}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
