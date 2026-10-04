// src/pages/CommunityPage.jsx - find people, who you follow, and the boards.
import React, { useState } from "react";
import { Link } from "react-router-dom";
import { Flame, Search, Trophy, Users } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import UserAvatar from "../components/social/UserAvatar.jsx";
import { useFollowing, useLeaderboard, useMyProfile, useUserSearch } from "../hooks/useSocial.js";
import { cn } from "../utils/cn.js";

const pct = (v) => (v == null ? "—" : `${v}%`);

function Row({ rank, username, avatarUrl, right, sub }) {
  return (
    <li>
      <Link to={`/u/${username}`} className="flex items-center gap-3 px-4 py-2.5 hover:bg-elevated">
        {rank != null ? <span className="tnum w-6 text-right text-sm font-semibold text-subtle">{rank}</span> : null}
        <UserAvatar username={username} url={avatarUrl} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-content">@{username}</p>
          {sub ? <p className="tnum truncate text-2xs text-muted">{sub}</p> : null}
        </div>
        <span className="tnum shrink-0 text-sm font-semibold text-content">{right}</span>
      </Link>
    </li>
  );
}

function Board({ icon: Icon, title, blurb, children, empty }) {
  return (
    <Card className="overflow-hidden">
      <div className="px-4 pb-2 pt-4">
        <p className="flex items-center gap-1.5 type-title"><Icon className="h-4 w-4 text-subtle" aria-hidden="true" />{title}</p>
        {blurb ? <p className="type-meta mt-0.5">{blurb}</p> : null}
      </div>
      {children ? <ul className="divide-y divide-line border-t border-line">{children}</ul>
        : <p className="border-t border-line px-4 py-4 text-sm text-muted">{empty}</p>}
    </Card>
  );
}

export default function CommunityPage() {
  const [q, setQ] = useState("");
  const me = useMyProfile();
  const search = useUserSearch(q);
  const following = useFollowing();
  const boards = useLeaderboard();
  const b = boards.data;

  return (
    <div className="space-y-4">
      <PageHeader title="Community" subtitle="Follow friends, see their picks, copy a slip." />

      {me.data && !me.data.username ? (
        <Card className="flex items-center justify-between gap-3 p-4">
          <p className="text-sm text-muted">Pick a username so friends can find you.</p>
          <Link to="/settings" className="shrink-0 text-sm font-semibold text-accent-text">Set username</Link>
        </Card>
      ) : null}

      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-subtle" aria-hidden="true" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find people by username"
               aria-label="Search usernames"
               className="w-full rounded-lg border border-line bg-surface py-2 pl-9 pr-3 text-sm text-content placeholder:text-subtle" />
        {q.trim().length >= 2 ? (
          <Card className={cn("absolute inset-x-0 top-full z-10 mt-1 overflow-hidden")}>
            {search.data?.length ? (
              <ul className="divide-y divide-line">{search.data.map((u) => <Row key={u.username} username={u.username} avatarUrl={u.avatar_url} />)}</ul>
            ) : <p className="px-4 py-3 text-sm text-muted">{search.isLoading ? "Searching…" : "No one found."}</p>}
          </Card>
        ) : null}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Board icon={Trophy} title="This week's leaders"
               blurb={b ? `Best win rate, ${b.min_slips}+ settled slips this week.` : null}
               empty="No one has enough slips this week yet.">
          {b?.weekly?.length ? b.weekly.map((r, i) => (
            <Row key={r.username} rank={i + 1} username={r.username} avatarUrl={r.avatar_url} right={pct(r.win_rate)} sub={`${r.won}-${r.lost}`} />
          )) : null}
        </Board>
        <Board icon={Flame} title="On fire" blurb={b ? `Current win streaks of ${b.min_streak}+ slips.` : null}
               empty="No hot streaks right now.">
          {b?.hot?.length ? b.hot.map((r, i) => (
            <Row key={r.username} rank={i + 1} username={r.username} avatarUrl={r.avatar_url} right={`W${r.streak}`} sub={`${pct(r.win_rate)} overall`} />
          )) : null}
        </Board>
      </div>

      <Board icon={Users} title="Following" empty="You're not following anyone yet.">
        {following.data?.length ? following.data.map((u) => (
          <Row key={u.username} username={u.username} avatarUrl={u.avatar_url}
               right={u.can_view ? pct(u.win_rate) : "Private"}
               sub={u.streak?.length ? `${u.streak.kind}${u.streak.length} streak` : null} />
        )) : null}
      </Board>
    </div>
  );
}
