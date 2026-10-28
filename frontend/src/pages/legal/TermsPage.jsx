// src/pages/legal/TermsPage.jsx - /terms. A draft for legal review (launch step 6).
import React from "react";
import { Link } from "react-router-dom";

import LegalLayout, { A, Bullets, Section } from "./LegalLayout.jsx";
import { GOVERNING_STATE, OPERATOR, SITE, SUPPORT_EMAIL } from "../../config/legal.js";
import { MIN_AGE } from "../../config/age.js";

export default function TermsPage() {
  return (
    <LegalLayout title="Terms of Service">
      <p>
        These terms are an agreement between you and {OPERATOR} ("{SITE}", "we", "us"), who runs {SITE}. By using the
        site or creating an account you agree to them. If you don't agree, don't use {SITE}.
      </p>

      <Section title="What Field Day is, and isn't">
        <p>
          {SITE} is a sports analytics site. It publishes statistical projections, probabilities, trends and records,
          and lets you keep track of bets you make elsewhere.
        </p>
        <Bullets items={[
          `${SITE} is not a sportsbook, casino or daily fantasy operator. We don't accept wagers, hold money for bets, pay winnings or offer prizes of any kind.`,
          "Everything here is information and entertainment, not betting, financial or professional advice.",
          "Projections and probabilities are estimates from past data. They are often wrong, and nothing is guaranteed.",
          "You alone decide whether and where to bet, and you're responsible for following the laws where you are.",
        ]} />
      </Section>

      <Section title="Who can use it">
        <p>
          You must be at least {MIN_AGE} to create an account, and old enough to enter a binding contract where you
          live. Betting and daily fantasy have their own minimum ages (often 21) set by your state and by the operators
          you use; meeting them is up to you.
        </p>
      </Section>

      <Section title="Your account">
        <Bullets items={[
          "Give accurate information and keep your sign-in secure. You're responsible for activity on your account.",
          "One person per account. Don't impersonate anyone or pick a username that's offensive or misleading.",
          "If you make your profile public, other signed-in users can see your username, picture and the picks you save. You can make it private again in Settings.",
          "You can download your data or delete your account at any time in Settings.",
        ]} />
      </Section>

      <Section title="Acceptable use">
        <p>Don't:</p>
        <Bullets items={[
          "scrape, copy in bulk, resell or republish our projections or data, or use them to build a competing service;",
          "use bots or automated tools beyond normal browsing, or try to get around limits or paid features;",
          "attack, overload, probe or reverse-engineer the site, or access other people's accounts;",
          "use Field Day for anything illegal, or to harass or mislead other people.",
        ]} />
        <p>We may suspend or close accounts that break these terms.</p>
      </Section>

      <Section title="Content and data">
        <p>
          The site's software, design, projections and text belong to us or our licensors. You may use them for your
          own personal, non-commercial purposes. Things you add (your username, picture, tracked bets) stay yours; you
          give us permission to store and display them to run the service, including on your public profile if you
          choose one.
        </p>
        <p>
          Statistics, schedules, injury reports and sportsbook lines come from third parties and may be late,
          incomplete or wrong. Team and league names and marks belong to their owners; {SITE} isn't affiliated with or
          endorsed by any league, team or sportsbook. NFL data is from nflverse, used under CC BY 4.0; soccer data is provided by the Football-Data.org API; college football data by CollegeFootballData.com; odds by The Odds API.
        </p>
      </Section>

      <Section title="Paid plans and refunds">
        <p>
          {SITE} is free to use. Field Pass is an optional subscription, $4.99 a month or $39.99 a year plus any
          sales tax, paid through Stripe. It renews automatically at the end of each period until you cancel. You can
          cancel any time in Settings &gt; Plan &gt; Manage billing; you keep Field Pass until the end of the period you
          paid for, and it then stops without further charge. Payments aren't refunded for partial periods, except where
          the law requires. If we change the price, we'll tell you before it applies to your next renewal. Field Pass
          buys more analytics on {SITE}; it is not a wager, entry fee or deposit, and it never pays out anything.
        </p>
      </Section>

      <Section title="No warranty">
        <p>
          {SITE} is provided "as is" and "as available". To the fullest extent the law allows, we make no warranties,
          express or implied, including about accuracy, availability or fitness for a particular purpose.
        </p>
      </Section>

      <Section title="Limitation of liability">
        <p>
          To the fullest extent the law allows, we aren't liable for any indirect, incidental or consequential loss, or
          for any money lost betting, whether or not you relied on {SITE}. Our total liability for any claim is limited
          to the greater of what you paid us in the 12 months before the claim and $50.
        </p>
      </Section>

      <Section title="Changes and ending">
        <p>
          We may change {SITE} or these terms. If a change is significant we'll say so on the site or by email before it
          takes effect; using {SITE} afterwards means you accept the new terms. You can stop using {SITE} and delete
          your account whenever you like.
        </p>
      </Section>

      <Section title="Law">
        <p>
          These terms are governed by the laws of the State of {GOVERNING_STATE}, USA, and disputes go to the courts
          there, except where the law where you live gives you rights that can't be waived.
        </p>
      </Section>

      <Section title="Contact">
        <p>
          Questions: <A href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</A>. See also the{" "}
          <Link to="/privacy" className="font-semibold text-accent-text hover:underline">Privacy Policy</Link> and{" "}
          <Link to="/responsible-gaming" className="font-semibold text-accent-text hover:underline">Responsible gaming</Link>.
        </p>
      </Section>
    </LegalLayout>
  );
}
