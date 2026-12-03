// src/pages/SettingsPage.jsx
import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAvatar, useMyProfile, useUpdateProfile } from "../hooks/useSocial.js";
import UserAvatar from "../components/social/UserAvatar.jsx";
import { toAvatarDataUrl } from "../utils/avatarImage.js";
import { LogOut } from "lucide-react";

import PageHeader from "../components/layout/PageHeader.jsx";
import Card, { CardBody, CardHeader } from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import ThemeToggle from "../components/ThemeToggle.jsx";
import LeagueSwitch from "../components/layout/LeagueSwitch.jsx";
import AccountDataCard from "../components/AccountDataCard.jsx";
import PlanCard from "../components/PlanCard.jsx";
import { useAuth } from "../contexts/AuthContext.jsx";
import { useTheme } from "../contexts/ThemeContext.jsx";
import { useUserSettings } from "../hooks/useUserSettings.js";
import { COPY } from "../copy/index.js";

function Row({ title, description, control }) {
  return (
    <div className="flex items-center justify-between gap-6 border-t border-line px-5 py-4 first:border-t-0">
      <div className="min-w-0">
        <p className="text-[0.9375rem] font-semibold text-content">{title}</p>
        {description ? <p className="type-body mt-0.5 text-sm">{description}</p> : null}
      </div>
      <div className="shrink-0">{control}</div>
    </div>
  );
}

// Handle + who sees your picks (backend core/social.py). Private by default.
function ProfileCard() {
  const me = useMyProfile();
  const update = useUpdateProfile();
  const [name, setName] = useState("");
  useEffect(() => { setName(me.data?.username ?? ""); }, [me.data?.username]);
  const dirty = name.trim().toLowerCase() !== (me.data?.username ?? "");
  const avatar = useAvatar();
  const [picError, setPicError] = useState(null);
  const pick = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setPicError(null);
    try {
      avatar.mutate(await toAvatarDataUrl(file), { onError: (err) => setPicError(err.message) });
    } catch (err) {
      setPicError(err.message);
    }
  };
  return (
    <Card>
      <CardHeader title="Profile" />
      <CardBody className="p-0">
        <Row
          title="Profile picture"
          description={picError ? <span className="text-negative">{picError}</span> : "Optional. Shown on Community and your profile."}
          control={
            <div className="flex items-center gap-2">
              <UserAvatar username={me.data?.username ?? "?"} url={me.data?.avatar_url} size="md" />
              <label className="inline-flex min-h-11 cursor-pointer items-center rounded border border-content px-3 text-sm font-semibold text-content hover:bg-elevated">
                {avatar.isPending ? "Uploading…" : me.data?.avatar_url ? "Change" : "Upload"}
                <input type="file" accept="image/*" className="sr-only" onChange={pick} disabled={avatar.isPending} />
              </label>
              {me.data?.avatar_url ? (
                <button type="button" onClick={() => avatar.mutate(null)} className="inline-flex min-h-11 items-center text-sm font-semibold text-negative hover:underline">Remove</button>
              ) : null}
            </div>
          }
        />
        <Row
          title="Username"
          description={me.data?.username ? <Link to={`/u/${me.data.username}`} className="text-accent-text">View your profile</Link>
            : "How friends find you. Not your real name unless you want it to be."}
          control={
            <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); update.mutate({ username: name }); }}>
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder="username" aria-label="Username"
                     className="w-36 min-h-11 rounded border border-content bg-canvas px-2 text-base text-content" />
              <Button size="sm" type="submit" disabled={!dirty || !name.trim()} loading={update.isPending}>Save</Button>
            </form>
          }
        />
        {update.isError ? <p role="alert" className="px-5 pb-3 text-sm text-negative">{update.error?.message}</p> : null}
        <Row
          title={COPY.picks.visibility}
          description="Public profiles can appear on the leaderboards."
          control={
            <select value={me.data?.visibility ?? "private"} aria-label={COPY.picks.visibility}
                    onChange={(e) => update.mutate({ visibility: e.target.value })}
                    className="min-h-11 rounded border border-content bg-canvas px-2 text-base text-content">
              <option value="private">Only me</option>
              <option value="followers">Followers</option>
              <option value="public">Everyone</option>
            </select>
          }
        />
      </CardBody>
    </Card>
  );
}

/** Settings > Display: the views and sport the app opens on (23d, 23k). */
function DisplayCard({ league, setLeague }) {
  const { theme } = useTheme();
  const { settings, update } = useUserSettings();
  const themeDescription = { light: "Always light.", dark: "Always dark.", system: "Follows your device." }[theme];
  const sel = "min-h-11 rounded border border-content bg-canvas px-2 text-base text-content";
  return (
    <Card>
      <CardHeader title="Display" />
      <div className="mt-2">
        <Row title="Theme" description={themeDescription} control={<ThemeToggle />} />
        <Row title="Default sport" description="The sport the app opens on."
             control={<LeagueSwitch league={league} setLeague={setLeague} className="w-40" />} />
        <Row title="Default picks view" description="What My Picks opens on. Saved to your account, on every device."
             control={
               <select aria-label="Default picks view" value={settings.default_picks_view} className={sel}
                       onChange={(e) => update({ default_picks_view: e.target.value })}>
                 <option value="calendar">{COPY.picks.calendar}</option>
                 <option value="list">{COPY.picks.history}</option>
               </select>
             } />
      </div>
    </Card>
  );
}

/** Settings > Developer: admins only - the server decides who sees it (23e). */
function DeveloperCard() {
  const { settings, update } = useUserSettings();
  if (!settings.can_use_dev_mode) return null;
  return (
    <Card>
      <CardHeader title="Developer" />
      <div className="mt-2">
        <Row title="Dev mode" description="Technical views, like the full Past Weeks scorecard. Shows a Dev mode badge."
             control={
               <input type="checkbox" role="switch" aria-label="Dev mode" checked={settings.dev_mode}
                      onChange={(e) => update({ dev_mode: e.target.checked })} className="h-5 w-5 accent-[rgb(var(--fd-content))]" />
             } />
      </div>
    </Card>
  );
}

export default function SettingsPage({ league, setLeague }) {
  const { user, logout } = useAuth();
  return (
    <div className="space-y-4">
      <PageHeader title="Settings" className="mb-2" />
      <DisplayCard league={league} setLeague={setLeague} />
      <ProfileCard />
      <Card>
        <CardHeader title="Account" />
        <div className="mt-2">
          <Row
            title="Signed in as"
            description={user?.email || "—"}
            control={
              user?.emailVerified ? (
                <span className="text-xs text-positive">Verified</span>
              ) : (
                <span className="text-xs text-subtle">Unverified</span>
              )
            }
          />
          <Row
            title="Sign out"
            description="End your session on this device."
            control={
              <Button variant="secondary" size="sm" onClick={logout}>
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                Sign out
              </Button>
            }
          />
        </div>
      </Card>
      <PlanCard />
      <AccountDataCard />
      <DeveloperCard />

      <CardBody className="px-1 py-0">
        <p className="type-agate flex flex-wrap gap-x-4">
          <span>Projections come from past box scores. They are not predictions or betting advice.</span>
          <Link to="/terms" className="text-accent-text hover:underline">Terms</Link>
          <Link to="/privacy" className="text-accent-text hover:underline">Privacy</Link>
        </p>
      </CardBody>
    </div>
  );
}
