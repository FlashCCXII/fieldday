// src/pages/legal/PrivacyPage.jsx - /privacy. A draft for legal review (launch step 6).
//
// Keep this true to the code: if a new service, cookie, tracker or kind of
// data is added, this page changes in the same commit.
import React from "react";
import { Link } from "react-router-dom";

import LegalLayout, { A, Bullets, Section } from "./LegalLayout.jsx";
import { OPERATOR, SITE, SUPPORT_EMAIL } from "../../config/legal.js";
import { MIN_AGE } from "../../config/age.js";

export default function PrivacyPage() {
  return (
    <LegalLayout title="Privacy Policy">
      <p>
        This explains what {SITE} (run by {OPERATOR}) collects, why, and what you can do about it. In short: we keep
        what's needed to run your account, we don't sell or share it for advertising, and you can download or delete it
        any time.
      </p>

      <Section title="What we collect">
        <Bullets items={[
          "Account: your email address and a sign-in ID from Google Firebase Authentication. If you sign in with Google, Google tells us your email; we never see your password.",
          "Profile: the username and picture you choose, whether your profile is public or private, and who you follow.",
          `Activity you add: the picks and slips you save, and the date you confirmed you're ${MIN_AGE} or older.`,
          "Field Pass billing: if you subscribe, Stripe collects your payment details. We never see or store your card number; we keep only Stripe's customer and subscription IDs, your plan, its status and renewal date.",
          "Technical: our host's server logs record IP addresses, browser type and the pages requested, for security and troubleshooting. Error reports are sent to Sentry without IP addresses, cookies or sign-in tokens.",
        ]} />
        <p>Browsing without an account doesn't create any personal record on our side beyond those server logs.</p>
      </Section>

      <Section title="Cookies and your browser">
        <p>
          We don't use advertising or tracking cookies, and there are no analytics tools on the site. Your browser
          stores a few settings on your device (theme, preferred league and sportsbook, your unsent bet slip), and
          Firebase keeps you signed in. Clearing your browser data removes them.
        </p>
      </Section>

      <Section title="How we use it">
        <Bullets items={[
          "to run your account and show you your picks, records and profile;",
          "to settle saved picks automatically from game results;",
          "to show your profile and picks to other signed-in users, only if you make your profile public;",
          "to keep the site secure, fix errors and answer messages you send us.",
        ]} />
        <p>We don't sell your personal information, and we don't share it for targeted advertising.</p>
      </Section>

      <Section title="Who processes it for us">
        <Bullets items={[
          "Render: hosts the site and its database (United States).",
          "Google Firebase: sign-in.",
          "Sentry: error reports.",
          "Stripe: Field Pass payments, receipts and sales tax.",
          "Cloudflare: domain and email routing for messages you send to our support address.",
          "Resend: emails we send.",
        ]} />
        <p>They handle data only to provide their service to us. We may also disclose information if the law requires it.</p>
      </Section>

      <Section title="How long we keep it">
        <p>
          Until you delete your account. Deleting it removes your profile, tracked bets and follows straight away;
          database backups that may still contain them expire within a few days. Server logs are kept for a short
          period by our host. If you were given Field Pass, a record of that grant (your email and its dates) stays
          in our admin log for accounting.
        </p>
      </Section>

      <Section title="Your choices and rights">
        <Bullets items={[
          <>Download everything we hold about your account, or delete it, in <Link to="/settings" className="font-semibold text-accent-text hover:underline">Settings</Link> under "Your data".</>,
          "Make your profile private at any time; private is the default.",
          <>Ask us anything about your data, or to correct it, at <A href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</A>. We'll answer within 30 days.</>,
        ]} />
        <p>Depending on where you live (for example California or Texas), you may have further rights under state law; contact us to use them.</p>
      </Section>

      <Section title="Age">
        <p>
          {SITE} accounts are for people {MIN_AGE} or older, and the site isn't directed at children. If you believe
          someone younger has an account, tell us and we'll delete it.
        </p>
      </Section>

      <Section title="Security">
        <p>
          Connections are encrypted (HTTPS), sign-in is handled by Google Firebase, and access to the database is
          restricted. No system is perfectly secure; if a breach affects your data we'll tell you as the law requires.
        </p>
      </Section>

      <Section title="Changes">
        <p>We'll update this page when our practices change, and say so on the site or by email for significant changes.</p>
      </Section>
    </LegalLayout>
  );
}
