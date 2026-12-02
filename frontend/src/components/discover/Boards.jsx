// src/components/discover/Boards.jsx
//
// The discovery boards' rows (item 20): Popular Picks, Top Pickers and the
// Leaderboard, as sheet rows (DESIGN.md). Every row puts OUR number beside
// the crowd or the picker's record: agreement or disagreement is the useful
// signal, and none of these are recommendations.

import React from "react";
import { Link } from "react-router-dom";
import { Check, X } from "lucide-react";

import DirectionTag from "../data/DirectionTag.jsx";
import UserAvatar from "../social/UserAvatar.jsx";
import CopyLineup from "../social/CopyLineup.jsx";
import { marketLabel } from "../../design/icons.js";
import { sheetTime } from "../../utils/sheet.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";

const D = COPY.discover;
const pct = (v) => (v == null ? "—" : `${Math.round(v)}%`);

export function PopularItem({ p, leagueName }) {
  return (
    <li className="flex min-h-12 items-center gap-3 py-2.5 pr-1">
      <div className="min-w-0 flex-1">
        <p className="type-row truncate">{p.name}</p>
        <p className="type-table mt-0.5 flex flex-wrap items-baseline gap-x-2">
          <DirectionTag direction={p.direction} line={p.line} />
          <span className="text-content">{marketLabel(p.prop_type)}</span>
          <span className="type-agate">
            {[leagueName, p.start_at ? sheetTime({ start_at: p.start_at }) : null, p.locked ? D.locked : null].filter(Boolean).join(", ")}
          </span>
        </p>
      </div>
      <div className="shrink-0 text-right">
        <p className="font-mono text-sm font-semibold tnum text-content">{D.users_n(p.users)}</p>
        <p className={cn("type-agate", p.model_agrees === false && "font-semibold text-warning")}>
          {D.ours(pct(p.model_p_hit))}{p.model_agrees === false ? `, ${D.disagrees}` : ""}
        </p>
      </div>
    </li>
  );
}

/** A result mark with its word: a check for won, a cross for lost (DESIGN.md, "Results"). */
function Result({ result }) {
  if (result === "WON") {
    return <span className="inline-flex items-center gap-1 text-sm font-semibold text-positive"><Check className="h-4 w-4" strokeWidth={2.5} aria-hidden="true" />{D.won}</span>;
  }
  if (result === "LOST") {
    return <span className="inline-flex items-center gap-1 text-sm font-semibold text-negative"><X className="h-4 w-4" strokeWidth={2.5} aria-hidden="true" />{D.lost}</span>;
  }
  return <span className="type-agate">{result === "PENDING" ? D.open : result}</span>;
}

export function PublicUserCard({ u, compact = false }) {
  return (
    <section className="min-w-0">
      <Link to={`/u/${u.username}`} className="flex min-h-12 items-center gap-3 border-b-[1.5px] border-line-strong py-2 pr-1 hover:bg-elevated">
        <UserAvatar username={u.username} url={u.avatar_url} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="type-row truncate">@{u.username}</p>
          <p className="type-agate flex flex-wrap gap-x-3">
            <span>{u.won}-{u.lost}, {u.win_rate}% won</span>
            {u.avg_probability != null ? <span>picks averaged {u.avg_probability}%</span> : null}
            {u.vs_expected != null ? <span>{u.vs_expected >= 0 ? "+" : ""}{u.vs_expected} vs expected</span> : null}
          </p>
        </div>
        {u.streak?.kind === "W" && u.streak.length >= 2 ? (
          <span className="shrink-0 font-mono text-sm font-semibold text-positive">W{u.streak.length}</span>
        ) : null}
      </Link>
      {!compact && u.plays?.length ? (
        <ul className="divide-y divide-line border-b border-line">
          {u.plays.map((play, i) => (
            <li key={i} className="flex items-start gap-3 py-2.5 pr-1">
              <div className="min-w-0 flex-1 space-y-1">
                {play.legs.map((l) => (
                  <p key={l.id} className="flex flex-wrap items-baseline gap-x-2 text-sm">
                    <span className="min-w-0 truncate font-semibold text-content">{l.player_name || l.team_name}</span>
                    <DirectionTag direction={l.direction} line={l.line} />
                    <span className="text-muted">{marketLabel(l.prop_type)}</span>
                    <span className="type-agate">{D.ours(pct(l.model_p_hit))}</span>
                  </p>
                ))}
              </div>
              <div className="flex shrink-0 flex-col items-end gap-1">
                <Result result={play.result} />
                {play.result === "PENDING" ? <CopyLineup slip={{ bets: play.legs }} /> : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

/** One person on a leaderboard: rank, avatar, @name, a note, and the figure. */
export function LeaderRow({ rank, username, avatarUrl, right, sub }) {
  return (
    <li>
      <Link to={`/u/${username}`} className="flex min-h-12 items-center gap-3 py-2 pr-1 hover:bg-elevated">
        {rank != null ? <span className="w-6 shrink-0 font-mono text-[0.8125rem] font-semibold text-accent-text">{rank}</span> : null}
        <UserAvatar username={username} url={avatarUrl} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="type-row truncate">@{username}</p>
          {sub ? <p className="type-agate truncate">{sub}</p> : null}
        </div>
        <span className="shrink-0 font-mono text-sm font-semibold tnum text-content">{right}</span>
      </Link>
    </li>
  );
}
