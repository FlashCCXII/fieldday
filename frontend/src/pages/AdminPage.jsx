// src/pages/AdminPage.jsx - /admin (launch step 10). Give or revoke Field
// Pass without payment and read the audit log. The server checks ADMIN_UIDS
// on every call (billing/entitlements.py); this page only shows what it allows.
import React, { useState } from "react";
import { AlertCircle } from "lucide-react";

import Card, { CardHeader } from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import { fmtDate } from "../utils/dates.js";
import { useAdminAudit, useAdminGrants, useEntitlements, useGrantMutations } from "../hooks/useEntitlements.js";

const SOURCES = [["tester", "Founding tester"], ["comp", "Complimentary"], ["dev", "Developer"], ["promo", "Promotion"]];
const field = "w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-content";

function GrantForm() {
  const { grant } = useGrantMutations();
  const [f, setF] = useState({ email: "", source: "tester", months: "12", reason: "" });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = (e) => {
    e.preventDefault();
    grant.mutate({ email: f.email.trim(), source: f.source, months: f.months ? Number(f.months) : null,
                   reason: f.reason.trim() || null },
                 { onSuccess: () => setF({ ...f, email: "", reason: "" }) });
  };
  return (
    <Card>
      <CardHeader title="Give Field Pass" />
      <form onSubmit={submit} className="mt-2 grid gap-3 px-5 pb-5 sm:grid-cols-2">
        <label className="text-sm text-muted sm:col-span-2">Email (they must have signed in once)
          <input type="email" required value={f.email} onChange={set("email")} className={`mt-1 ${field}`} />
        </label>
        <label className="text-sm text-muted">Type
          <select value={f.source} onChange={set("source")} className={`mt-1 ${field}`}>
            {SOURCES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label className="text-sm text-muted">Months (empty = no end date)
          <input type="number" min="1" max="120" value={f.months} onChange={set("months")} className={`mt-1 ${field}`} />
        </label>
        <label className="text-sm text-muted sm:col-span-2">Reason
          <input value={f.reason} onChange={set("reason")} className={`mt-1 ${field}`} placeholder="e.g. founding tester" />
        </label>
        {grant.error ? <p role="alert" className="text-sm text-negative sm:col-span-2">{grant.error.message}</p> : null}
        {grant.isSuccess ? <p className="text-sm text-positive sm:col-span-2">Granted.</p> : null}
        <div className="sm:col-span-2"><Button type="submit" loading={grant.isPending}>Give Field Pass</Button></div>
      </form>
    </Card>
  );
}

function GrantList() {
  const [email, setEmail] = useState("");
  const [filter, setFilter] = useState("");
  const q = useAdminGrants(filter);
  const { revoke } = useGrantMutations();
  const rows = q.data ?? [];
  return (
    <Card>
      <CardHeader title="Grants" />
      <div className="mt-2 space-y-3 px-5 pb-5">
        <form onSubmit={(e) => { e.preventDefault(); setFilter(email.trim()); }} className="flex gap-2">
          <input type="email" placeholder="Filter by email" value={email} onChange={(e) => setEmail(e.target.value)}
                 className={field} />
          <Button type="submit" variant="secondary" size="sm">Filter</Button>
        </form>
        {q.error ? <p role="alert" className="text-sm text-negative">{q.error.message}</p> : null}
        {!rows.length && !q.isLoading ? <p className="text-sm text-muted">No grants yet.</p> : null}
        <ul className="divide-y divide-line text-sm">
          {rows.map((g) => (
            <li key={g.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <div className="min-w-0">
                <p className="truncate font-medium text-content">{g.email}{g.username ? ` (@${g.username})` : ""}</p>
                <p className="text-xs text-muted">
                  {g.source} · {fmtDate(g.starts_at)} → {g.expires_at ? fmtDate(g.expires_at) : "no end"}
                  {g.reason ? ` · ${g.reason}` : ""}
                  {g.revoked_at ? ` · revoked ${fmtDate(g.revoked_at)}` : ""}
                </p>
              </div>
              {!g.revoked_at ? (
                <Button size="sm" variant="secondary" loading={revoke.isPending && revoke.variables?.id === g.id}
                        onClick={() => { if (window.confirm(`Revoke Field Pass for ${g.email}?`)) revoke.mutate({ id: g.id }); }}>
                  Revoke
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}

function AuditList() {
  const q = useAdminAudit();
  return (
    <Card>
      <CardHeader title="Audit log" />
      <ul className="mt-2 divide-y divide-line px-5 pb-5 text-xs text-muted">
        {(q.data ?? []).slice(0, 50).map((a) => (
          <li key={a.id} className="py-1.5">
            <span className="text-content">{a.action}</span> {a.target_email ?? ""} · {fmtDate(a.created_at)}
            {a.details?.source ? ` · ${a.details.source}` : ""}{a.details?.reason ? ` · ${a.details.reason}` : ""}
            {a.actor_user_id ? "" : " · by CLI"}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export default function AdminPage() {
  const e = useEntitlements();
  if (e.isLoading) return <div className="skeleton h-40 rounded-card" />;
  if (!e.data?.is_admin) {
    return <Card><EmptyState icon={AlertCircle} title="Admins only" description="Your account isn't on the admin list." /></Card>;
  }
  return (
    <div className="space-y-4">
      <PageHeader title="Admin" />
      <GrantForm />
      <GrantList />
      <AuditList />
    </div>
  );
}
