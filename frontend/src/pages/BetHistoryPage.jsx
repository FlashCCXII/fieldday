// src/pages/BetHistoryPage.jsx
import React from "react";
import { AlertCircle, ClipboardList } from "lucide-react";

import Card, { CardBody } from "../components/ui/Card.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useBets } from "../hooks/useBets.js";

const STATUS_TONE = { WON: "positive", LOST: "negative", PUSH: "neutral", PENDING: "warning" };

function BetRow({ bet }) {
  return (
    <li className="flex items-center justify-between gap-4 border-t border-line px-5 py-3.5 first:border-t-0">
      <div className="min-w-0">
        <p className="truncate text-sm font-medium text-content">
          {bet.player_name || bet.team_name || "Unknown"}
        </p>
        <p className="tnum mt-0.5 text-sm text-muted">
          {bet.prop_type}{" "}
          <span className={bet.direction === "OVER" ? "text-positive" : "text-negative"}>
            {bet.direction === "OVER" ? "Over" : "Under"} {bet.line}
          </span>
        </p>
        <p className="mt-0.5 truncate text-xs text-subtle">vs {bet.opponent_name || "—"}</p>
      </div>
      <Badge tone={STATUS_TONE[bet.status] || "neutral"}>{bet.status}</Badge>
    </li>
  );
}

export default function BetHistoryPage() {
  const { data: bets, isLoading, isError, error, refetch } = useBets();

  if (isLoading) {
    return (
      <Card>
        <CardBody className="space-y-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="skeleton h-16" />
          ))}
        </CardBody>
      </Card>
    );
  }

  // Previously a failed fetch rendered the same "you haven't tracked any bets"
  // message as a genuinely empty list, hiding real errors.
  if (isError) {
    return (
      <Card>
        <EmptyState
          icon={AlertCircle}
          tone="negative"
          title="Couldn't load your bets"
          description={error?.message}
          action={
            <Button variant="secondary" size="sm" onClick={() => refetch()}>
              Retry
            </Button>
          }
        />
      </Card>
    );
  }

  if (!bets?.length) {
    return (
      <Card>
        <EmptyState
          icon={ClipboardList}
          title="No tracked bets yet"
          description="Run a projection, enter a betting line, and track it to see it here."
        />
      </Card>
    );
  }

  return (
    <Card>
      <ul>
        {bets.map((bet) => (
          <BetRow key={bet.id} bet={bet} />
        ))}
      </ul>
    </Card>
  );
}
