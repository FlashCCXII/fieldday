// src/components/layout/PageHeader.jsx
//
// Every screen's title block, so page titles share one type role and spacing.

import React from "react";
import { cn } from "../../utils/cn.js";

export default function PageHeader({ overline, title, subtitle, actions, className }) {
  return (
    <header className={cn("mb-6 flex flex-wrap items-end justify-between gap-3", className)}>
      <div className="min-w-0">
        {overline ? <p className="type-overline">{overline}</p> : null}
        <h1 className="mt-0.5 font-display text-display-md uppercase tracking-wide text-content sm:text-display-lg">
          {title}
        </h1>
        {subtitle ? <p className="type-body mt-1 max-w-2xl">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </header>
  );
}
