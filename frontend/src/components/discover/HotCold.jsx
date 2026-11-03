// src/components/discover/HotCold.jsx - Hot & Cold (items 20, 26a).
//
// Filters use the shared filter bar (26d): sport chips ("All" first, the
// user's last-used sport by default), stat chips with "More", Hot / Cold /
// Both and Last 5 / Last 10. All of it is in the URL.
//
// Layout follows 26e: a few cards per section and "See all" for the rest.
// A card says the record in words with its sample size, shows the dots, and
// puts our own pick beside it - agreement is the useful signal. Tapping a
// card opens the player on that stat. These are trends, not picks.
import React, { useMemo } from "react";
import { Link } from "react-router-dom";
import { Flame, Snowflake, Sparkles } from "lucide-react";

import Card from "../ui/Card.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import PlayerAvatar from "../data/PlayerAvatar.jsx";
import SportIcon from "../brand/SportIcon.jsx";
import SeeAll from "../filters/SeeAll.jsx";
import { Segmented, SportChips, StatChips } from "../filters/FilterBar.jsx";
import { useTrends } from "../../hooks/useHub.js";
import { useLeagues } from "../../hooks/useLeagues.js";
import { useUrlFilters } from "../../hooks/useUrlFilters.js";
import { initialLeague } from "../../utils/league.js";
import { marketLabel } from "../../design/icons.js";
import { COPY } from "../../copy/index.js";
import { cn } from "../../utils/cn.js";
import { windowOf } from "../../utils/trends.js";

const T = COPY.hotCold;
const DEFAULTS = { sport: "", stat: "", side: "both", window: "10" };
const PER_SECTION = 4;

/** Dots for the window: filled = over today's line. Newest on the left. */
function Dots({ values, line }) {
  return (
    <span className="flex gap-0.5" aria-hidden="true">
      {values.map((v, i) => (
        <span key={i} title={String(v)}
              className={cn("h-2 w-2 rounded-full", v > line ? "bg-positive" : v < line ? "bg-negative/70" : "bg-subtle")} />
      ))}
    </span>
  );
}

export function HotColdCard({ t, n = 10, hot }) {
  const w = windowOf(t, n);
  const side = hot ? "OVER" : "UNDER";
  const hits = hot ? w.overs : w.unders;
  const modelSide = t.projection == null ? null : t.projection > t.line ? "OVER" : "UNDER";
  const rolesOff = t.context?.clean === false
    ? Math.min(t.context.current_team_games ?? t.games, t.context.current_role_games ?? t.games) : null;
  return (
    <Link to={`/players/${t.league}/${encodeURIComponent(t.player_id)}?market=${encodeURIComponent(t.market)}`}
          className="flex h-full flex-col gap-2 rounded-card border border-line bg-surface p-3 transition-colors hover:border-line-strong">
      <div className="flex items-center gap-2.5">
        <PlayerAvatar name={t.player_name} teamColor={t.team_color} size="sm" />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-semibold text-content">{t.player_name}</span>
          <span className="block truncate text-2xs text-subtle">{t.team_abbr} · {t.matchup}</span>
        </span>
        <SportIcon league={t.league} size={14} title={t.league.toUpperCase()} className="shrink-0 text-subtle" />
      </div>
      <p className="text-sm text-content">
        <span className="font-semibold">{marketLabel(t.market)}</span>
        <span className="text-muted"> · Line {t.line}</span>
      </p>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className={cn("tnum text-sm font-semibold", hot ? "text-positive" : "text-negative")}>{T.record(hits, w.games, side)}</span>
        <Dots values={(t.values ?? []).slice(0, n)} line={t.line} />
      </div>
      <p className="mt-auto text-xs text-muted">
        {modelSide ? (
          <>
            {T.ourPick(modelSide, modelSide === side ? t.p_side : null)}
            <span className={cn("ml-1.5 font-semibold", modelSide === side ? "text-positive" : "text-warning")}>
              {modelSide === side ? T.agree : T.disagree}
            </span>
          </>
        ) : null}
      </p>
      {rolesOff != null ? <span className="w-max rounded bg-elevated px-1.5 py-0.5 text-2xs text-subtle">{T.role(rolesOff, t.games)}</span> : null}
    </Link>
  );
}

function Section({ title, icon: Icon, tone, items, n, hot }) {
  if (!items.length) return null;      // hide a board with nothing to show
  return (
    <section className="space-y-2">
      <h2 className={cn("flex items-center gap-1.5 type-title", tone)}>
        <Icon className="h-4 w-4" aria-hidden="true" /> {title} <span className="text-xs font-normal text-subtle">({items.length})</span>
      </h2>
      <SeeAll items={items} limit={PER_SECTION} title={`${title} - ${n === 5 ? T.last5 : T.last10}`}
              keyOf={(t) => `${t.league}-${t.player_id}-${t.market}`}
              searchText={(t) => `${t.player_name} ${t.team_abbr} ${marketLabel(t.market)}`}
              listClassName="grid gap-2 sm:grid-cols-2 xl:grid-cols-4" sheetListClassName="grid gap-2 sm:grid-cols-2"
              buttonLabel={T.seeAll(items.length)}
              render={(t) => <HotColdCard t={t} n={n} hot={hot} />} />
    </section>
  );
}

const rank = (n, hot) => (a, b) => {
  const wa = windowOf(a, n), wb = windowOf(b, n);
  const share = (w) => (hot ? w.overs : w.unders) / Math.max(1, w.games);
  return share(wb) - share(wa) || wb.games - wa.games || (b.streak?.length ?? 0) - (a.streak?.length ?? 0);
};

export default function HotCold() {
  const q = useTrends("all");
  const { leagues } = useLeagues();
  const [f, set] = useUrlFilters(DEFAULTS, { remember: "fieldday-hotcold" });
  const items = useMemo(() => q.data?.items ?? [], [q.data]);
  const withData = q.data?.leagues ?? [];
  const sportLeagues = leagues.filter((l) => withData.includes(l.id) || l.id === f.sport);
  // Default: the user's last-used sport, if it has trends; otherwise All.
  const last = initialLeague();
  const sport = f.sport || (withData.includes(last) ? last : "all");
  const n = f.window === "5" ? 5 : 10;
  const inSport = items.filter((t) => sport === "all" || t.league === sport);
  const statKey = (t) => (sport === "all" ? `${t.league}:${t.market}` : t.market);
  const counts = inSport.reduce((m, t) => m.set(statKey(t), (m.get(statKey(t)) ?? 0) + 1), new Map());
  const stats = [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([k]) => k);
  const statLabel = (k) => (k.includes(":") ? `${marketLabel(k.split(":")[1])} (${k.split(":")[0].toUpperCase()})` : marketLabel(k));
  const shown = inSport.filter((t) => !f.stat || statKey(t) === f.stat);
  const hot = shown.filter((t) => windowOf(t, n).hot).sort(rank(n, true));
  const cold = shown.filter((t) => windowOf(t, n).cold).sort(rank(n, false));

  if (q.isLoading) return <div className="skeleton h-72 rounded-card" />;
  return (
    <div className="space-y-4">
      <div className="space-y-2">
        {sportLeagues.length ? (
          <SportChips leagues={sportLeagues} value={sport} onChange={(v) => set({ sport: v, stat: "" })} />
        ) : null}
        <StatChips stats={stats} value={f.stat} onChange={(v) => set({ stat: v })} label={statLabel} />
        <div className="flex flex-wrap items-center gap-2">
          <Segmented label="Hot or cold" value={f.side} onChange={(v) => set({ side: v })}
                     options={[["both", T.both], ["hot", T.hot], ["cold", T.cold]]} />
          <Segmented label="Games" value={String(n)} onChange={(v) => set({ window: v })}
                     options={[["10", T.last10], ["5", T.last5]]} />
        </div>
        <p className="text-xs text-muted">{T.rule(n)} {T.notPicks}</p>
      </div>
      {(f.side !== "cold" && hot.length) || (f.side !== "hot" && cold.length) ? (
        <>
          {f.side !== "cold" ? <Section title={T.hot} icon={Flame} tone="text-positive" items={hot} n={n} hot /> : null}
          {f.side !== "hot" ? <Section title={T.cold} icon={Snowflake} tone="text-negative" items={cold} n={n} hot={false} /> : null}
        </>
      ) : (
        <Card><EmptyState icon={Sparkles} title={T.empty} description={q.data?.note || T.emptyHint} /></Card>
      )}
    </div>
  );
}
