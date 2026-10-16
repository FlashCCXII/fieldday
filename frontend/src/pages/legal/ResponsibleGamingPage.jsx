// src/pages/legal/ResponsibleGamingPage.jsx - /responsible-gaming (launch step 6).
// Never behind a paywall, linked from every page's footer.
import React from "react";
import { Link } from "react-router-dom";

import LegalLayout, { A, Bullets, Section } from "./LegalLayout.jsx";
import { HELPLINE, SITE } from "../../config/legal.js";

export default function ResponsibleGamingPage() {
  return (
    <LegalLayout title="Responsible gaming">
      <div className="rounded-lg border border-accent/40 bg-accent/5 p-4 text-content">
        <p className="font-semibold">Need to talk to someone?</p>
        <p className="mt-1">
          The National Problem Gambling Helpline is free, confidential and open 24/7. Call or text{" "}
          <A href={HELPLINE.tel}>{HELPLINE.name}</A> ({HELPLINE.digits}), or <A href={HELPLINE.chat}>chat online</A>.
          In a crisis, call 911 or 988.
        </p>
      </div>

      <Section title="Projections aren't promises">
        <p>
          {SITE} gives probabilities, not certainties. A 65% pick loses about one time in three, and losing streaks are
          normal even when the numbers are right. Our <Link to="/past-weeks" className="font-semibold text-accent-text hover:underline">Past weeks</Link> page shows how our
          projections actually did, misses included.
        </p>
      </Section>

      <Section title="Keep it fun">
        <Bullets items={[
          "Set a budget you can afford to lose before you start, and stick to it.",
          "Never chase losses or bet money meant for bills, rent or savings.",
          "Set time and deposit limits in your sportsbook or fantasy app.",
          "Don't bet to escape stress, boredom or a bad day, or after drinking.",
          "Take breaks, and keep track of what you spend. The bet tracker here can help you see it honestly.",
        ]} />
      </Section>

      <Section title="Signs it may be a problem">
        <Bullets items={[
          "betting more than you planned, or needing bigger bets for the same excitement;",
          "chasing losses, borrowing money or hiding betting from people close to you;",
          "feeling restless or irritable when you try to cut back;",
          "betting getting in the way of work, school, money or relationships.",
        ]} />
        <p>
          If any of these sound familiar, take NCPG's <A href={HELPLINE.selfTest}>short self-assessment</A> or reach out
          to the helpline above.
        </p>
      </Section>

      <Section title="Take a break">
        <p>
          Sportsbooks and fantasy apps let you set limits, take a cooling-off period or self-exclude; look in your
          account settings there. Many states also run self-exclusion programs and local support:{" "}
          <A href={HELPLINE.byState}>find help in your state</A>.
        </p>
      </Section>

      <Section title="About Field Day">
        <p>
          {SITE} doesn't accept wagers or offer prizes, and has no deals with sportsbooks. Accounts are for adults
          only, and betting is only legal for people old enough where they live.
        </p>
      </Section>
    </LegalLayout>
  );
}
