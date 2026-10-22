// src/pages/PlayOfDayHistoryPage.jsx - every Play of the Day, hits and misses (23f).
// Dropping the losers would be cherry-picking: they're all here.
import React from "react";
import { Sparkles } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import { usePlayOfDayHistory } from "../hooks/useHub.js";
import { marketLabel } from "../design/icons.js";
import { cn } from "../utils/cn.js";

const RESULT = { hit: ["Hit", "text-positive"], miss: ["Missed", "text-negative"], push: ["Tie", "text-muted"],
                 dnp: ["Didn't play", "text-subtle"] };

export default function PlayOfDayHistoryPage() {
  const q = usePlayOfDayHistory();
  const plays = q.data?.plays ?? [];
  const rec = q.data?.record;
  return (
    <div className="space-y-4">
      <PageHeader title="Past plays of the day"
                  subtitle={rec?.n ? `${rec.hits} of ${rec.n} hit. Every play is listed, wins and losses.` : "Every play is listed, wins and losses."} />
      {q.isLoading ? <div className="skeleton h-48 rounded-card" /> : plays.length ? (
        <Card className="overflow-hidden">
          <ul className="divide-y divide-line">
            {plays.map((p) => {
              const [label, tone] = RESULT[p.outcome] ?? ["Pending", "text-subtle"];
              return (
                <li key={p.day} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm">
                  <span className="tnum w-20 text-xs text-subtle">{p.day}</span>
                  <span className="min-w-0 flex-1 truncate text-content">
                    {p.player_name} · {p.side === "OVER" ? "Over" : "Under"} {p.line} {marketLabel(p.market).toLowerCase()}
                    <span className="text-muted"> · {p.chance}%</span>
                  </span>
                  <span className={cn("text-xs font-semibold", tone)}>{label}{p.actual != null ? ` (${p.actual})` : ""}</span>
                </li>
              );
            })}
          </ul>
        </Card>
      ) : <Card><EmptyState icon={Sparkles} title="No plays yet" description="The first Play of the Day appears at 10am ET." /></Card>}
    </div>
  );
}
