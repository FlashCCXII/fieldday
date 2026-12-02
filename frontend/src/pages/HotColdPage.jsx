// src/pages/HotColdPage.jsx - Hot & Cold as its own tab (DESIGN.md, "Pages").
// The board itself (filters in the URL, sections, See all) is
// components/discover/HotCold.jsx.
import React from "react";

import PageHeader from "../components/layout/PageHeader.jsx";
import HotCold from "../components/discover/HotCold.jsx";
import { COPY } from "../copy/index.js";

export default function HotColdPage() {
  return (
    <div>
      <PageHeader title={COPY.hotCold.title} subtitle={COPY.hotCold.subtitle} />
      <HotCold />
    </div>
  );
}
