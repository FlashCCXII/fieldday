// src/pages/legal/LegalLayout.jsx - shared shell for Terms, Privacy and
// Responsible gaming (launch step 6). Text lives in each page; who runs the
// site and how to reach them come from config/legal.js.
import React from "react";
import { Link } from "react-router-dom";

import PageHeader from "../../components/layout/PageHeader.jsx";
import { UPDATED } from "../../config/legal.js";

export function Section({ title, children }) {
  return (
    <section className="space-y-2">
      <h2 className="type-section">{title}</h2>
      <div className="space-y-2">{children}</div>
    </section>
  );
}

export function Bullets({ items }) {
  return (
    <ul className="list-disc space-y-1 pl-5">
      {items.map((t, i) => <li key={i}>{t}</li>)}
    </ul>
  );
}

export const A = ({ href, children }) => (
  <a href={href} target={href.startsWith("http") ? "_blank" : undefined} rel="noreferrer"
     className="font-semibold text-accent-text hover:underline">{children}</a>
);

const PAGES = [["/terms", "Terms"], ["/privacy", "Privacy"], ["/responsible-gaming", "Responsible gaming"]];

export default function LegalLayout({ title, children }) {
  return (
    <div className="space-y-4">
      <PageHeader title={title} />
      <div className="type-body max-w-prose space-y-6 border-t-[1.5px] border-line-strong pt-4">
        <p className="type-agate">Last updated {UPDATED}</p>
        {children}
      </div>
      <nav aria-label="Legal" className="flex flex-wrap gap-3 px-1 text-xs text-subtle">
        {PAGES.map(([to, label]) => <Link key={to} to={to} className="hover:underline">{label}</Link>)}
      </nav>
    </div>
  );
}
