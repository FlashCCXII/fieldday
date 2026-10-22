// src/components/PlanCard.jsx - Settings > Plan (launch step 10): Free or
// Field Pass, and why (paid, or comped until a date). Admins get a link to
// the grant tools.
import React from "react";
import { Link } from "react-router-dom";

import Card, { CardHeader } from "./ui/Card.jsx";
import { useEntitlements } from "../hooks/useEntitlements.js";
import { fmtDate } from "../utils/dates.js";
import { COPY } from "../copy/index.js";

const SOURCE = { dev: "developer access", comp: "complimentary", promo: "promotion", tester: "founding tester" };

export default function PlanCard() {
  const q = useEntitlements();
  const e = q.data;
  if (!e) return null;
  const until = fmtDate(e.expires_at);
  let detail = COPY.plan.freeBlurb;
  if (e.source === "subscription") detail = until ? `${e.renews ? "Renews" : "Ends"} ${until}.` : "Active.";
  else if (e.comped) detail = `${SOURCE[e.source] ?? "Complimentary"}${until ? `, until ${until}` : ", no end date"}.`;
  return (
    <Card>
      <CardHeader title="Plan" />
      <div className="mt-2 flex items-center justify-between gap-4 px-5 pb-5">
        <div>
          <p className="text-sm font-semibold text-content">{e.plan_name}</p>
          <p className="mt-0.5 text-sm text-muted">{detail}</p>
        </div>
        {e.is_admin ? <Link to="/admin" className="text-sm font-semibold text-accent-text hover:underline">Admin</Link> : null}
      </div>
    </Card>
  );
}
