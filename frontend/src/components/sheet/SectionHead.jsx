// src/components/sheet/SectionHead.jsx - a section of the sheet opens with
// its head over the heavy Ink rule: the title on the left, an agate note or
// a link on the right (DESIGN.md, "Section head").
import React from "react";
import { Link } from "react-router-dom";
import { cn } from "../../utils/cn.js";

export default function SectionHead({ title, note, to, linkLabel, id, className }) {
  return (
    <div className={cn("flex items-baseline justify-between gap-3 border-b-[1.5px] border-line-strong pb-1.5", className)}>
      <h2 id={id} className="type-section">{title}</h2>
      <span className="flex items-baseline gap-3">
        {note ? <span className="type-agate">{note}</span> : null}
        {to ? (
          <Link to={to} className="inline-flex min-h-11 items-center text-sm font-semibold text-accent-text hover:underline">
            {linkLabel}
          </Link>
        ) : null}
      </span>
    </div>
  );
}
