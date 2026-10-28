// src/components/PlanCard.jsx - Settings > Plan: Free or Field Pass, and why
// (paid, or comped until a date). Free accounts get Subscribe buttons that
// open Stripe Checkout; subscribers get "Manage billing" (Stripe's portal).
// After Checkout, Stripe sends the user back to /settings?billing=success&
// session_id=... and we confirm it straight away (/billing/sync) instead of
// waiting on the webhook. Admins get a link to the grant tools.
import React, { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import Card, { CardHeader } from "./ui/Card.jsx";
import Button from "./ui/Button.jsx";
import { useBilling, useEntitlements } from "../hooks/useEntitlements.js";
import { fmtDate } from "../utils/dates.js";
import { COPY } from "../copy/index.js";

const SOURCE = { dev: "developer access", comp: "complimentary", promo: "promotion", tester: "founding tester" };

function useCheckoutReturn(billing) {
  const [params, setParams] = useSearchParams();
  const [notice, setNotice] = useState(null);
  const done = useRef(false);
  useEffect(() => {
    const state = params.get("billing");
    if (!state || done.current) return;
    done.current = true;
    const sessionId = params.get("session_id");
    if (state === "success") {
      setNotice(COPY.plan.pending);
      if (sessionId) billing.sync.mutate(sessionId, { onSuccess: (e) => e?.plan === "field_pass" && setNotice(COPY.plan.welcome) });
    } else if (state === "cancel") {
      setNotice(COPY.plan.cancelled);
    }
    params.delete("billing");
    params.delete("session_id");
    setParams(params, { replace: true });
  }, [params, setParams, billing.sync]);
  return notice;
}

export default function PlanCard() {
  const q = useEntitlements();
  const billing = useBilling();
  const notice = useCheckoutReturn(billing);
  const e = q.data;
  if (!e) return null;
  const until = fmtDate(e.expires_at);
  const paid = e.source === "subscription";
  let detail = COPY.plan.freeBlurb;
  if (paid) detail = `${e.interval === "year" ? "Yearly" : "Monthly"}. ${until ? `${e.renews ? "Renews" : "Ends"} ${until}.` : "Active."}`;
  else if (e.comped) detail = `${SOURCE[e.source] ?? "Complimentary"}${until ? `, until ${until}` : ", no end date"}.`;
  const error = billing.checkout.error || billing.portal.error;
  const busy = billing.checkout.isPending || billing.portal.isPending;
  return (
    <Card>
      <CardHeader title="Plan" />
      <div className="mt-2 space-y-3 px-5 pb-5">
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-semibold text-content">{e.plan_name}</p>
            <p className="mt-0.5 text-sm text-muted">{detail}</p>
          </div>
          {e.is_admin ? <Link to="/admin" className="text-sm font-semibold text-accent-text hover:underline">Admin</Link> : null}
        </div>

        {notice ? <p role="status" className="rounded-md bg-accent/10 px-3 py-2 text-sm text-accent-text">{notice}</p> : null}

        {e.billing_enabled && e.plan === "free" ? (
          <div className="space-y-2">
            <p className="text-sm text-content">{COPY.plan.pitch}</p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" disabled={busy} loading={billing.checkout.isPending && billing.checkout.variables === "month"}
                      onClick={() => billing.checkout.mutate("month")}>{COPY.plan.monthly}</Button>
              <Button size="sm" variant="secondary" disabled={busy}
                      loading={billing.checkout.isPending && billing.checkout.variables === "year"}
                      onClick={() => billing.checkout.mutate("year")}>
                {COPY.plan.yearly} <span className="ml-1 text-xs font-normal opacity-80">{COPY.plan.yearlySave}</span>
              </Button>
            </div>
            {e.billing_test_mode ? <p className="text-xs text-subtle">{COPY.plan.testMode}</p> : null}
          </div>
        ) : null}

        {e.billing_enabled && paid ? (
          <div className="flex flex-wrap items-center gap-3">
            <Button size="sm" variant="secondary" loading={billing.portal.isPending} disabled={busy}
                    onClick={() => billing.portal.mutate()}>{COPY.plan.manage}</Button>
            <p className="text-xs text-subtle">{COPY.plan.manageHelp}</p>
          </div>
        ) : null}

        {error ? <p role="alert" className="text-sm text-negative">{error.message || "Something went wrong. Try again."}</p> : null}
      </div>
    </Card>
  );
}
