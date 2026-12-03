// src/components/AccountDataCard.jsx - Settings > Your data (launch step 6).
//
// Download everything stored about the account (GET /me/export) or delete it
// (DELETE /me, backend core/account.py). Both are free and always will be:
// the Privacy Policy promises them.
//
// Deleting: the server removes the data first, then the browser removes the
// Firebase sign-in record. Firebase refuses that last part when the sign-in
// is old; the data is already gone by then, and the message says so.

import React, { useState } from "react";
import { Download, Trash2 } from "lucide-react";

import Card, { CardHeader } from "./ui/Card.jsx";
import Button from "./ui/Button.jsx";
import Modal from "./ui/Modal.jsx";
import { useAuth } from "../contexts/AuthContext.jsx";
import { API_BASE, api } from "../services/api.js";
import { deleteSignIn } from "../services/auth.js";

const CONFIRM_WORD = "DELETE";

export default function AccountDataCard() {
  const { token, logout } = useAuth();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [done, setDone] = useState("");

  const download = async () => {
    setBusy("export");
    setError("");
    try {
      const res = await fetch(`${API_BASE}/me/export`, { headers: { Authorization: `Bearer ${token}` } });
      if (!res.ok) throw new Error(`Download failed (${res.status})`);
      const url = URL.createObjectURL(await res.blob());
      const a = Object.assign(document.createElement("a"), { href: url, download: "fieldday-data.json" });
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message || "Download failed.");
    } finally {
      setBusy("");
    }
  };

  const remove = async () => {
    setBusy("delete");
    setError("");
    try {
      await api.delete("/me", token);
      const signIn = await deleteSignIn();
      setDone(signIn.ok
        ? "Your account and all its data are deleted."
        : "Your Field Day data is deleted. Your sign-in record couldn't be removed because your sign-in is old: sign in once more and delete again to remove it, or email support@fielddayplays.com.");
    } catch (err) {
      setError(err.message || "Delete failed. Nothing was removed.");
    } finally {
      setBusy("");
    }
  };

  const close = () => {
    if (done) logout();
    setOpen(false);
    setTyped("");
  };

  return (
    <Card>
      <CardHeader title="Your data" />
      <div className="mt-2 space-y-3 px-5 pb-5">
        <p className="text-sm text-muted">Download everything stored about your account, or delete the account and all of it.</p>
        {error && !open ? <p role="alert" className="text-sm text-negative">{error}</p> : null}
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" onClick={download} loading={busy === "export"}>
            <Download className="h-3.5 w-3.5" aria-hidden="true" /> Download my data
          </Button>
          <Button variant="secondary" size="sm" onClick={() => setOpen(true)} className="text-negative">
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" /> Delete account
          </Button>
        </div>
      </div>
      <Modal open={open} onClose={close} title={done ? "Account deleted" : "Delete your account?"}>
        {done ? (
          <div className="space-y-4">
            <p className="text-sm text-content">{done}</p>
            <Button className="w-full" onClick={close}>Done</Button>
          </div>
        ) : (
          <div className="space-y-4">
            <p className="text-sm text-muted">
              This permanently deletes your profile, every saved pick and slip, and your follows. It can't be undone.
              Download your data first if you want a copy.
            </p>
            <label className="block text-sm text-content">
              Type <span className="font-semibold">{CONFIRM_WORD}</span> to confirm
              <input value={typed} onChange={(e) => setTyped(e.target.value)} disabled={busy === "delete"}
                     className="mt-1 min-h-11 w-full rounded border border-content bg-canvas px-3 text-base text-content" />
            </label>
            {error ? <p role="alert" className="text-sm text-negative">{error}</p> : null}
            <div className="flex gap-2">
              <Button className="flex-1 bg-negative text-white hover:bg-negative/90" onClick={remove}
                      disabled={typed !== CONFIRM_WORD} loading={busy === "delete"}>
                Delete permanently
              </Button>
              <Button variant="secondary" onClick={close} disabled={busy === "delete"}>Cancel</Button>
            </div>
          </div>
        )}
      </Modal>
    </Card>
  );
}
