// src/components/discover/HotCold.jsx - Hot & Cold (items 20, 26a).
//
// Filters use the shared filter bar (26d): sport tabs ("All" first, the
// user's last-used sport by default), stat tabs with "More", Hot / Cold /
// Both and Last 5 / Last 10. All of it is in the URL.
//
// Each section is a list of form lines (DESIGN.md, "Form line"): the record
// in words with its sample size, the marks in the row's temperature, and our
// own side beside it (agreement is the useful signal). A few per section and
// "See all" for the rest (26e). Tapping one opens the player on that stat.
// These are trends, not picks.
import React, { useMemo } from "react";

import SeeAll from "../filters/SeeAll.jsx";
import SectionHead from "../sheet/SectionHead.jsx";
import FormLine from "../sheet/FormLine.jsx";
import { Segmented, SportChips, StatChips } from "../filters/FilterBar.jsx";
import { useTrends } from "../../hooks/useHub.js";
import { useLeagues } from "../../hooks/useLeagues.js";
import { useUrlFilters } from "../../hooks/useUrlFilters.js";
import { initialLeague } from "../../utils/league.js";
import { marketLabel } from "../../design/icons.js";
import { COPY } from "../../copy/index.js";
import { windowOf } from "../../utils/trends.js";

const T = COPY.hotCold;
const DEFAULTS = { sport: "", stat: "", side: "both", window: "10" };
const PER_SECTION = 6;

function Section({ id, title, note, items, n }) {
  if (!items.length) return null;      // hide a board with nothing to show
  return (
    <section aria-labelledby={id} className="min-w-0">
      <SectionHead id={id} title={title} note={note} />
      <SeeAll items={items} limit={PER_SECTION} title={`${title}, ${n === 5 ? T.last5 : T.last10}`}
              keyOf={(t) => `${t.league}-${t.player_id}-${t.market}`}
              searchText={(t) => `${t.player_name} ${t.team_abbr} ${marketLabel(t.market)}`}
              listClassName="divide-y divide-line border-b border-line" sheetListClassName="divide-y divide-line px-4"
              buttonLabel={T.seeAll(items.length)}
              render={(t) => <FormLine t={t} n={n} />} />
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
  const short = Object.fromEntries(leagues.map((l) => [l.id, l.short_name]));
  const statLabel = (k) => {
    if (!k.includes(":")) return marketLabel(k);
    const [lg, market] = k.split(":");
    return `${marketLabel(market)} (${short[lg] ?? lg.toUpperCase()})`;
  };
  const shown = inSport.filter((t) => !f.stat || statKey(t) === f.stat);
  const hot = shown.filter((t) => windowOf(t, n).hot).sort(rank(n, true));
  const cold = shown.filter((t) => windowOf(t, n).cold).sort(rank(n, false));

  if (q.isLoading) return <div className="skeleton h-72" />;
  const both = f.side === "both";
  return (
    <div className="space-y-6">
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
        <p className="type-agate">{T.rule(n)} {T.notPicks}</p>
      </div>
      {(f.side !== "cold" && hot.length) || (f.side !== "hot" && cold.length) ? (
        // Side by side on desktop when both are shown.
        <div className={both ? "grid gap-x-10 gap-y-8 lg:grid-cols-2" : "max-w-3xl"}>
          {f.side !== "cold" ? <Section id="hot" title={T.hot} note={T.count(hot.length, "hot")} items={hot} n={n} /> : null}
          {f.side !== "hot" ? <Section id="cold" title={T.cold} note={T.count(cold.length, "cold")} items={cold} n={n} /> : null}
        </div>
      ) : (
        <div className="border-t-[1.5px] border-line-strong py-4">
          <p className="type-row">{T.empty}</p>
          <p className="type-body mt-1 text-sm">{q.data?.note || T.emptyHint}</p>
        </div>
      )}
    </div>
  );
}
