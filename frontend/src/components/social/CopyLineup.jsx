// src/components/social/CopyLineup.jsx
//
// "Copy" on someone's slip. Re-checks every leg first (backend /copy-check)
// and says what changed - line moved, player out, game started - instead of
// replaying a stale slip. Only legs that are still live go on your slip, at
// the CURRENT posted line where it has moved.

import React, { useState } from "react";
import { Copy } from "lucide-react";

import Modal from "../ui/Modal.jsx";
import Button from "../ui/Button.jsx";
import { useBetSlip } from "../../contexts/BetSlipContext.jsx";
import { useCopyCheck } from "../../hooks/useSocial.js";
import { selectionFromBet } from "../../utils/quickAdd.js";
import { marketLabel } from "../../design/icons.js";
import { cn } from "../../utils/cn.js";

const STATUS = {
  ok: { label: "Ready", tone: "text-positive" },
  line_moved: { label: "Line moved", tone: "text-warning" },
  started: { label: "Started", tone: "text-subtle" },
  out: { label: "Ruled out", tone: "text-negative" },
  unavailable: { label: "Unavailable", tone: "text-subtle" },
};
const COPYABLE = new Set(["ok", "line_moved"]);

export default function CopyLineup({ slip }) {
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState(false);
  const check = useCopyCheck();
  const slipCtx = useBetSlip();

  const start = (e) => {
    e?.stopPropagation();
    setOpen(true);
    setDone(false);
    check.mutate(slip.bets.map((b) => b.id));
  };
  const results = Object.fromEntries((check.data ?? []).map((r) => [r.bet_id, r]));
  const copyable = slip.bets.filter((b) => COPYABLE.has(results[b.id]?.status));

  const addAll = () => {
    for (const b of copyable) slipCtx.add(selectionFromBet(b, results[b.id].current_line));
    setDone(true);
  };

  return (
    <>
      <button type="button" onClick={start}
              className="inline-flex items-center gap-1 rounded-md border border-line px-2 py-1 text-2xs font-semibold text-muted hover:border-accent hover:text-accent-text">
        <Copy className="h-3 w-3" aria-hidden="true" /> Copy
      </button>
      <Modal open={open} onClose={() => setOpen(false)} title="Copy this slip">
        {check.isPending ? (
          <div className="space-y-2">{slip.bets.map((b) => <div key={b.id} className="skeleton h-10" />)}</div>
        ) : check.isError ? (
          <p className="text-sm text-negative">{check.error?.message || "Couldn't check this slip."}</p>
        ) : (
          <div className="space-y-4">
            <ul className="divide-y divide-line rounded-lg border border-line">
              {slip.bets.map((b) => {
                const r = results[b.id];
                const st = STATUS[r?.status] ?? STATUS.unavailable;
                return (
                  <li key={b.id} className="flex items-center justify-between gap-3 px-3 py-2.5">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-content">{b.player_name || b.team_name}</p>
                      <p className="truncate text-xs text-muted">
                        {marketLabel(b.prop_type)} · {b.direction === "UNDER" ? "Under" : "Over"} {r?.current_line ?? b.line}
                        {r?.message ? ` · ${r.message}` : ""}
                      </p>
                    </div>
                    <span className={cn("shrink-0 text-xs font-semibold", st.tone)}>{st.label}</span>
                  </li>
                );
              })}
            </ul>
            {done ? (
              <p role="status" className="text-sm font-medium text-positive">Added {copyable.length} to your slip.</p>
            ) : (
              <Button className="w-full" size="lg" disabled={!copyable.length} onClick={addAll}>
                {copyable.length
                  ? `Add ${copyable.length} ${copyable.length === 1 ? "pick" : "picks"} to slip`
                  : "Nothing left to copy"}
              </Button>
            )}
          </div>
        )}
      </Modal>
    </>
  );
}
