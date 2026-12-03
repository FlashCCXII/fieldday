// src/components/AgeGate.jsx - launch step 5.
//
// A signed-in account that hasn't confirmed the minimum age (Google sign-ups,
// and everyone who joined before the rule) is asked once. The server records
// it (POST /me/age-confirmation) and refuses bet tracking until then
// (backend core/age.py), so this dialog is the explanation, not the guard.
// Closing it signs out: the account can't be used without the confirmation.

import React, { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import Modal from "./ui/Modal.jsx";
import Button from "./ui/Button.jsx";
import { useAuth } from "../contexts/AuthContext.jsx";
import { useMyProfile } from "../hooks/useSocial.js";
import { api } from "../services/api.js";
import { MIN_AGE } from "../config/age.js";

export default function AgeGate() {
  const { token, logout } = useAuth();
  const profile = useMyProfile();
  const qc = useQueryClient();
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const needed = profile.data && profile.data.age_confirmed === false;
  if (!needed) return null;
  const minAge = profile.data.min_age ?? MIN_AGE;

  const confirm = async () => {
    setBusy(true);
    setError("");
    try {
      await api.post("/me/age-confirmation", { confirmed: true }, token);
      await qc.invalidateQueries({ queryKey: ["social"] });
    } catch (err) {
      setError(err.message || "Couldn't save that. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open onClose={() => logout()} title={`Confirm you're ${minAge}+`}
           description="One quick check before you use your account.">
      <div className="space-y-4">
        <p className="text-sm text-muted">
          Field Day accounts are for people {minAge} or older. Field Day is a sports analytics site: it takes no
          wagers and isn't a sportsbook.
        </p>
        <label className="flex items-start gap-2 text-sm text-content">
          <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} disabled={busy}
                 className="mt-0.5 h-5 w-5 shrink-0 accent-[rgb(var(--fd-content))]" />
          <span>I'm {minAge} or older</span>
        </label>
        {error ? <p role="alert" className="text-sm text-negative">{error}</p> : null}
        <div className="flex gap-2">
          <Button className="flex-1" onClick={confirm} disabled={!checked} loading={busy}>Continue</Button>
          <Button variant="secondary" onClick={() => logout()} disabled={busy}>Sign out</Button>
        </div>
      </div>
    </Modal>
  );
}
