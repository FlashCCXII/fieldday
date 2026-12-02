// src/pages/CommunityPage.jsx - Community: find people and who you follow.
// The boards (This Week's Leaders, On Fire, Top Pickers) live on Discover's
// Leaderboard tab (DESIGN.md, "Pages").
import React, { useState } from "react";
import { Link } from "react-router-dom";
import { Search } from "lucide-react";

import PageHeader from "../components/layout/PageHeader.jsx";
import SectionHead from "../components/sheet/SectionHead.jsx";
import { LeaderRow } from "../components/discover/Boards.jsx";
import { useFollowing, useMyProfile, useUserSearch } from "../hooks/useSocial.js";
import { COPY } from "../copy/index.js";

const C = COPY.community;
const pct = (v) => (v == null ? "—" : `${v}%`);

export default function CommunityPage() {
  const [q, setQ] = useState("");
  const me = useMyProfile();
  const search = useUserSearch(q);
  const following = useFollowing();

  return (
    <div className="max-w-3xl space-y-8">
      <div className="space-y-4">
        <PageHeader title={COPY.nav.community} subtitle={C.subtitle} className="!mb-0" />
        {me.data && !me.data.username ? (
          <p className="flex flex-wrap items-baseline justify-between gap-3 border-y border-line py-3 text-[0.9375rem] text-muted">
            {C.pickUsername}
            <Link to="/settings" className="inline-flex min-h-11 items-center font-semibold text-accent-text hover:underline">{C.setUsername}</Link>
          </p>
        ) : null}
        <label className="flex min-h-12 items-center gap-2 rounded border border-content bg-surface px-3">
          <Search className="h-5 w-5 shrink-0 text-muted" strokeWidth={1.75} aria-hidden="true" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={C.search} aria-label={C.search} type="search"
                 className="w-full bg-transparent text-base text-content outline-none placeholder:text-subtle" />
        </label>
        <Link to="/discover?tab=leaderboard" className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
          {C.seeLeaderboard}
        </Link>
      </div>

      {q.trim().length >= 2 ? (
        <section aria-labelledby="people" className="min-w-0">
          <SectionHead id="people" title={C.people} />
          {search.data?.length ? (
            <ul className="divide-y divide-line border-b border-line">
              {search.data.map((u) => <LeaderRow key={u.username} username={u.username} avatarUrl={u.avatar_url} />)}
            </ul>
          ) : <p className="type-body py-3 text-sm">{search.isLoading ? C.searching : C.noOne}</p>}
        </section>
      ) : null}

      <section aria-labelledby="following" className="min-w-0">
        <SectionHead id="following" title={C.following} />
        {following.data?.length ? (
          <ul className="divide-y divide-line border-b border-line">
            {following.data.map((u) => (
              <LeaderRow key={u.username} username={u.username} avatarUrl={u.avatar_url}
                         right={u.can_view ? pct(u.win_rate) : C.private}
                         sub={u.streak?.length ? C.streak(u.streak.kind, u.streak.length) : null} />
            ))}
          </ul>
        ) : <p className="type-body py-3 text-sm">{C.notFollowing}</p>}
      </section>
    </div>
  );
}
