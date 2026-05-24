"use client";

import { useState } from "react";
import DashboardLayout from "@/components/dashboard-layout";
import IncidentsQueue from "@/components/incidents-queue";
import ThreatTelemetry from "@/components/threat-telemetry";
import WebSocketStream from "@/components/websocket-stream";
import AISummarySidebar from "@/components/ai-summary-sidebar";

export default function DashboardPage() {
  const [wsConnected, setWsConnected] = useState(false);
  const [wsEventCount, setWsEventCount] = useState(0);

  return (
    <DashboardLayout
      sidebarContent={<AISummarySidebar />}
      wsConnected={wsConnected}
      wsEventCount={wsEventCount}
    >
      <div className="mx-auto max-w-7xl space-y-6">
        {/* Threat Telemetry Panel */}
        <section>
          <ThreatTelemetry />
        </section>

        {/* Main grid: Incidents Queue + WebSocket Stream */}
        <div className="grid gap-6 lg:grid-cols-3">
          {/* Incidents Queue — takes 2/3 width on large screens */}
          <div className="lg:col-span-2">
            <IncidentsQueue />
          </div>

          {/* Real-time WebSocket Alert Stream — takes 1/3 width */}
          <div>
            <WebSocketStream
              onConnectedChange={setWsConnected}
              onEventCount={setWsEventCount}
            />
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
