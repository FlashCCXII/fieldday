// src/components/discover/Boards.jsx
//
// The discovery boards' rows (item 20), shared by Home's previews and the
// Discover page so the two can't show the same thing two ways.
//
// Every row puts the MODEL's number beside the trend / the crowd / the
// bettor's record - agreement or disagreement is the useful signal, and none
// of these are recommendations.

import React from "react";
import { Link } from "react-router-dom";

import Card from "../ui/Card.jsx";
import PlayerAvatar from "../data/PlayerAvatar.jsx";
import DirectionTag from "../data/DirectionTag.jsx";
import UserAvatar from "../social/UserAvatar.jsx";
import CopyLineup from "../social/CopyLineup.jsx";
import SportIcon from "../brand/SportIcon.jsx";
import { marketLabel } from "../../design/icons.js";
import { formatStart } from "../../utils/games.js";
import { cn } from "../../utils/cn.js";

const pct = (v) => (v == null ? "—" : `${Math.round(v)}%`);

/** Dots for the last 10: filled = over today's line. Newest on the left. */
function Strip({ values, line }) {
  return (
    <span className="flex gap-0.5" aria-hidden="true">
      {values.map((v, i) => (
        <span key={i} title={`${v}`}
              className={cn("h-2 w-2 rounded-full", v > line ? "bg-positive" : v < line ? "bg-negative/70" : "bg-subtle")} />
      ))}
    </span>
  );
}

export function TrendItem({ t }) {
  const hits = t.side === "OVER" ? t.overs : t.unders;
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-3">
      <Link to={`/players/${t.league}/${encodeURIComponent(t.player_id)}`} className="flex min-w-0 flex-1 items-center gap-2.5">
        <PlayerAvatar name={t.player_name} teamColor={t.team_color} size="sm" />
        <span className="min-w-0">
          <span className="block truncate text-sm font-semibold text-content">{t.player_name}</span>
          <span className="block truncate text-2xs text-subtle">
            {t.position} · {t.team_abbr} · {marketLabel(t.market)} · {t.matchup}
          </span>
        </span>
      </Link>
      <div className="flex items-center gap-2">
        <DirectionTag direction={t.side} line={t.line} />
        <span className="tnum text-sm font-semibold text-content">{hits}/{t.games}</span>
        <Strip values={t.values} line={t.line} />
      </div>
      <div className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 pl-10 text-2xs text-muted">
        {t.streak?.length >= 3 ? <span>{t.streak.length} straight {t.streak.side === "OVER" ? "overs" : "unders"}</span> : null}
        <span>
          Model: {t.projection == null ? "—" : t.projection} · {pct(t.p_side)} {t.side === "OVER" ? "over" : "under"}
          {t.agrees === false ? <span className="ml-1 font-semibold text-warning">disagrees</span> : null}
          {t.agrees === true ? <span className="ml-1 text-positive">agrees</span> : null}
        </span>
        {t.context?.clean === false ? (
          <span className="rounded bg-elevated px-1 text-subtle"
                title="Games with his current team / in his current role">
            {Math.min(t.context.current_team_games, t.context.current_role_games)}/{t.games} in current team & role
          </span>
        ) : null}
        {t.book ? <span className="text-subtle">line: {t.book}</span> : null}
      </div>
    </li>
  );
}

export function PopularItem({ p }) {
  return (
    <li className="flex items-center gap-3 px-4 py-3">
      <SportIcon league={p.league} size={14} className="shrink-0 text-subtle" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold text-content">{p.name}</p>
        <p className="truncate text-2xs text-subtle">
          {marketLabel(p.prop_type)}{p.start_at ? ` · ${formatStart({ start_at: p.start_at })}` : ""}{p.locked ? " · locked" : ""}
        </p>
      </div>
      <DirectionTag direction={p.direction} line={p.line} />
      <div className="w-24 text-right">
        <p className="tnum text-sm font-semibold text-content">{p.users} users</p>
        <p className={cn("tnum text-2xs", p.model_agrees === false ? "text-warning" : "text-muted")}>
          model {pct(p.model_p_hit)}{p.model_agrees === false ? " · disagrees" : ""}
        </p>
      </div>
    </li>
  );
}

export function PublicUserCard({ u, compact = false }) {
  return (
    <Card className="overflow-hidden">
      <Link to={`/u/${u.username}`} className="flex items-center gap-3 px-4 py-3 hover:bg-elevated">
        <UserAvatar username={u.username} url={u.avatar_url} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-content">@{u.username}</p>
          <p className="tnum text-2xs text-muted">
            {u.won}–{u.lost} · {u.win_rate}% won
            {u.avg_probability != null ? ` · picks averaged ${u.avg_probability}%` : ""}
            {u.vs_expected != null ? ` · ${u.vs_expected >= 0 ? "+" : ""}${u.vs_expected} vs expected` : ""}
          </p>
        </div>
        {u.streak?.kind === "W" && u.streak.length >= 2 ? (
          <span className="tnum shrink-0 rounded-md bg-positive/10 px-1.5 py-0.5 text-xs font-semibold text-positive">
            W{u.streak.length}
          </span>
        ) : null}
      </Link>
      {!compact && u.plays?.length ? (
        <ul className="divide-y divide-line border-t border-line">
          {u.plays.map((play, i) => (
            <li key={i} className="flex items-start gap-3 px-4 py-2.5">
              <div className="min-w-0 flex-1 space-y-1">
                {play.legs.map((l) => (
                  <p key={l.id} className="flex items-center gap-2 text-xs">
                    <span className="min-w-0 truncate font-medium text-content">{l.player_name || l.team_name}</span>
                    <span className="truncate text-subtle">{marketLabel(l.prop_type)}</span>
                    <DirectionTag direction={l.direction} line={l.line} />
                    <span className="tnum text-subtle">{pct(l.model_p_hit)}</span>
                  </p>
                ))}
              </div>
              <div className="flex shrink-0 flex-col items-end gap-1">
                <span className={cn("text-2xs font-semibold",
                  play.result === "WON" ? "text-positive" : play.result === "LOST" ? "text-negative" : "text-muted")}>
                  {play.result === "PENDING" ? "Open" : play.result}
                </span>
                {play.result === "PENDING" ? <CopyLineup slip={{ bets: play.legs }} /> : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}
