"use client";

import { useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import DashboardLayout from "@/components/dashboard-layout";
import IncidentsQueue from "@/components/incidents-queue";
import ThreatTelemetry from "@/components/threat-telemetry";
import WebSocketStream from "@/components/websocket-stream";
import AISummarySidebar from "@/components/ai-summary-sidebar";
import { WorkloadDashboard } from "@/components/workload-dashboard";
import { AnalystComparisonTable } from "@/components/analyst-comparison-table";
import { LiveAlertsBanner } from "@/components/live-alerts-banner";

export default function DashboardPage() {
  const router = useRouter();
  const [wsConnected, setWsConnected] = useState(false);
  const [wsEventCount, setWsEventCount] = useState(0);
  const [activeIncidentId, setActiveIncidentId] = useState<string | null>(null);

  const handleInvestigate = useCallback(
    (incidentId: string) => {
      router.push(`/investigation/${incidentId}`);
    },
    [router],
  );

  const handleSelectIncident = useCallback(
    (incidentId: string | null) => {
      setActiveIncidentId((prev) =>
        prev === incidentId ? null : incidentId,
      );
    },
    [],
  );

  return (
    <DashboardLayout
      sidebarContent={
        <AISummarySidebar incidentId={activeIncidentId} />
      }
      wsConnected={wsConnected}
      wsEventCount={wsEventCount}
    >
      <div className="mx-auto max-w-7xl space-y-6">
        {/* Live Alerts Banner — real-time escalation, SLA breach, overload alerts */}
        <section>
          <LiveAlertsBanner />
        </section>

        {/* Threat Telemetry Panel */}
        <section>
          <ThreatTelemetry />
        </section>

        {/* Main grid: Incidents Queue + WebSocket Stream */}
        <div className="grid gap-6 lg:grid-cols-3">
          {/* Incidents Queue — takes 2/3 width on large screens */}
          <div className="lg:col-span-2">
            <IncidentsQueue
              onInvestigate={handleInvestigate}
              onSelectIncident={handleSelectIncident}
            />
          </div>

          {/* Real-time WebSocket Alert Stream — takes 1/3 width */}
          <div>
            <WebSocketStream
              onConnectedChange={setWsConnected}
              onEventCount={setWsEventCount}
            />
          </div>
        </div>

        {/* Workload Visibility Section */}
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Analyst Workload Dashboard */}
          <div>
            <WorkloadDashboard />
          </div>

          {/* Analyst Comparison Table */}
          <div>
            <AnalystComparisonTable />
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
