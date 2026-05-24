"use client";

import { useState } from "react";
import {
  Sparkles,
  BrainCircuit,
  TrendingUp,
  Shield,
  AlertTriangle,
  Info,
  ChevronDown,
  ChevronRight,
  Bot,
  Lightbulb,
} from "lucide-react";

interface InsightCard {
  id: string;
  title: string;
  description: string;
  type: "threat" | "pattern" | "recommendation" | "trend";
  severity?: "low" | "medium" | "high" | "critical";
  timestamp: string;
}

const INSIGHT_ICONS: Record<string, React.ReactNode> = {
  threat: <Shield className="h-3.5 w-3.5 text-red-400" />,
  pattern: <BrainCircuit className="h-3.5 w-3.5 text-purple-400" />,
  recommendation: <Lightbulb className="h-3.5 w-3.5 text-amber-400" />,
  trend: <TrendingUp className="h-3.5 w-3.5 text-blue-400" />,
};

const MOCK_INSIGHTS: InsightCard[] = [
  {
    id: "1",
    title: "Correlation Spike Detected",
    description:
      "3 alerts from Wazuh share the same source IP (10.0.0.42) within 15 minutes. Possible lateral movement pattern. Recommended: escalate to investigation.",
    type: "threat",
    severity: "high",
    timestamp: "2 min ago",
  },
  {
    id: "2",
    title: "IOC Match Confidence Increase",
    description:
      "VirusTotal + AbuseIPDB both flag 10.0.0.99 as malicious (86% consensus). Confidence score upgraded to 72. Previous score: 45.",
    type: "pattern",
    timestamp: "8 min ago",
  },
  {
    id: "3",
    title: "Triage Priority Adjustment",
    description:
      "Incident INC-2026-0421 escalated from medium to high due to entity recurrence (user 'jdoe' appears in 4 distinct alerts).",
    type: "recommendation",
    severity: "medium",
    timestamp: "15 min ago",
  },
  {
    id: "4",
    title: "Threat Intel Refresh",
    description:
      "New OTX pulse published for APT group targeting SOC environments. 3 of your IOCs overlap with this pulse. Review recommended.",
    type: "trend",
    timestamp: "32 min ago",
  },
  {
    id: "5",
    title: "False Positive Pattern",
    description:
      "Alert ID ALT-2026-0421-009 shows 92% similarity to 3 previously dismissed alerts from the same source. Auto-suppression recommended.",
    type: "recommendation",
    severity: "low",
    timestamp: "1h ago",
  },
];

function InsightCard({ insight }: { insight: InsightCard }) {
  return (
    <div className="group rounded-lg border border-soc-700/40 bg-soc-800/40 p-3 transition-all duration-200 hover:border-soc-600/60 hover:bg-soc-800/60">
      <div className="flex items-start gap-2.5">
        <div className="mt-0.5 flex-shrink-0">
          {INSIGHT_ICONS[insight.type] || (
            <Info className="h-3.5 w-3.5 text-soc-400" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h4 className="text-xs font-semibold text-soc-200">
              {insight.title}
            </h4>
            {insight.severity && (
              <span
                className={`inline-block h-1.5 w-1.5 flex-shrink-0 rounded-full ${
                  insight.severity === "critical"
                    ? "bg-severity-critical"
                    : insight.severity === "high"
                    ? "bg-severity-high"
                    : insight.severity === "medium"
                    ? "bg-severity-medium"
                    : "bg-severity-low"
                }`}
              />
            )}
          </div>
          <p className="mt-1 text-xs leading-relaxed text-soc-400">
            {insight.description}
          </p>
          <p className="mt-1.5 text-[10px] text-soc-600">{insight.timestamp}</p>
        </div>
      </div>
    </div>
  );
}

export default function AISummarySidebar() {
  const [expandedSection, setExpandedSection] = useState<string | null>(
    "insights",
  );

  const toggleSection = (id: string) => {
    setExpandedSection((prev) => (prev === id ? null : id));
  };

  return (
    <div className="flex h-full flex-col bg-soc-900">
      {/* Sidebar header */}
      <div className="border-b border-soc-700/50 px-4 py-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-purple-600 to-indigo-600 shadow-lg shadow-purple-600/20">
            <Bot className="h-4 w-4 text-white" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-soc-100">AI Analyst</h2>
            <p className="text-[10px] text-soc-500">Explainable intelligence</p>
          </div>
        </div>
      </div>

      {/* Content area */}
      <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
        {/* Summary section */}
        <div className="glass-panel rounded-xl p-3">
          <div className="flex items-start gap-2.5">
            <Sparkles className="mt-0.5 h-4 w-4 flex-shrink-0 text-amber-400" />
            <div>
              <h3 className="text-xs font-semibold text-soc-200">
                Current Triage Summary
              </h3>
              <p className="mt-1.5 text-xs leading-relaxed text-soc-400">
                <strong className="text-soc-300">284 incidents</strong> in the
                last 24 hours.{" "}
                <strong className="text-red-400">23 critical</strong> — 3 from
                known APT infrastructure. Entity recurrence detected across 14
                incidents suggesting coordinated activity. IOC consensus is{" "}
                <strong className="text-purple-400">76% malicious</strong>.
              </p>
              <div className="mt-3 grid grid-cols-3 gap-2">
                <div className="rounded-lg bg-soc-800/60 p-2 text-center">
                  <p className="text-lg font-bold text-red-400">23</p>
                  <p className="text-[10px] text-soc-500">Critical</p>
                </div>
                <div className="rounded-lg bg-soc-800/60 p-2 text-center">
                  <p className="text-lg font-bold text-orange-400">89</p>
                  <p className="text-[10px] text-soc-500">High</p>
                </div>
                <div className="rounded-lg bg-soc-800/60 p-2 text-center">
                  <p className="text-lg font-bold text-soc-300">172</p>
                  <p className="text-[10px] text-soc-500">Low/Med</p>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Collapsible: Recent Insights */}
        <div>
          <button
            onClick={() => toggleSection("insights")}
            className="flex w-full items-center justify-between rounded-lg px-1 py-2 text-xs font-semibold text-soc-300 transition-colors hover:text-soc-100"
          >
            <div className="flex items-center gap-2">
              <BrainCircuit className="h-4 w-4" />
              <span>Explainable Insights</span>
            </div>
            {expandedSection === "insights" ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" />
            )}
          </button>

          {expandedSection === "insights" && (
            <div className="mt-2 space-y-2">
              {MOCK_INSIGHTS.map((insight) => (
                <InsightCard key={insight.id} insight={insight} />
              ))}
            </div>
          )}
        </div>

        {/* Explainability factors */}
        <div className="glass-panel rounded-xl p-3">
          <div className="flex items-center gap-2">
            <Info className="h-3.5 w-3.5 text-blue-400" />
            <h3 className="text-xs font-semibold text-soc-200">
              Why this matters
            </h3>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-soc-500">
            Each insight is traceable to specific data points — IOC matches from
            VirusTotal/AbuseIPDB/OTX, entity recurrence patterns, and scorer
            breakdowns. No black boxes; every recommendation includes its
            evidence chain.
          </p>
        </div>
      </div>
    </div>
  );
}
