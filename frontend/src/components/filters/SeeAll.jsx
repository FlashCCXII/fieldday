// src/components/filters/SeeAll.jsx - the "no giant lists" rule (item 26e).
//
// Shows the first few items, then a "See all (N)" button that opens a
// full-height window with every item (and a search box when there are many).
// Use it anywhere a list would run past about six items.
import React, { useMemo, useState } from "react";
import { Search } from "lucide-react";

import Modal from "../ui/Modal.jsx";
import Button from "../ui/Button.jsx";
import { cn } from "../../utils/cn.js";

export default function SeeAll({
  items, render, limit = 6, title, keyOf = (_, i) => i, searchText, className, listClassName,
  sheetListClassName, as: List = "ul", buttonLabel,
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const shown = items.slice(0, limit);
  const term = q.trim().toLowerCase();
  const filtered = useMemo(
    () => (term && searchText ? items.filter((it) => searchText(it).toLowerCase().includes(term)) : items),
    [items, term, searchText],
  );
  return (
    <div className={className}>
      <List className={listClassName}>{shown.map((it, i) => <React.Fragment key={keyOf(it, i)}>{render(it, i)}</React.Fragment>)}</List>
      {items.length > limit ? (
        <div className="mt-2">
          <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>{buttonLabel ?? `See all (${items.length})`}</Button>
        </div>
      ) : null}
      <Modal open={open} onClose={() => { setOpen(false); setQ(""); }} title={title} bodyClassName="p-0">
        {searchText && items.length > 12 ? (
          <label className="m-4 mb-0 flex items-center gap-2 rounded-md border border-line bg-canvas px-2">
            <Search className="h-4 w-4 text-subtle" aria-hidden="true" />
            <input value={q} onChange={(e) => setQ(e.target.value)} aria-label={`Search ${title}`} placeholder="Search"
                   className="w-full bg-transparent py-2 text-sm text-content outline-none" />
          </label>
        ) : null}
        <div className="max-h-[70vh] overflow-y-auto p-4">
          {filtered.length ? (
            <List className={cn(sheetListClassName ?? listClassName)}>
              {filtered.map((it, i) => <React.Fragment key={keyOf(it, i)}>{render(it, i)}</React.Fragment>)}
            </List>
          ) : <p className="py-6 text-center text-sm text-subtle">Nothing matches.</p>}
        </div>
      </Modal>
    </div>
  );
}
