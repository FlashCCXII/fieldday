// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { lineGap, pickSd, sdFromBounds } from "../utils/lineGap.js";
import LineGapNotice from "../components/data/LineGapNotice.jsx";
import { COPY } from "../copy/index.js";

describe("lineGap", () => {
  it("backup turned starter: projected 30 vs a 75 line is major", () => {
    expect(lineGap(30, 75)).toBe("major");
  });
  it("25% to 40% is noticeable, under 25% is nothing", () => {
    expect(lineGap(70, 100)).toBe("noticeable");
    expect(lineGap(80, 100)).toBe(null);
  });
  it("works above the line too", () => {
    expect(lineGap(145, 100)).toBe("major");
  });
  it("small lines (under 5) need the projection's sd", () => {
    expect(lineGap(0.2, 1.5)).toBe(null);
  });
  it("small lines are measured in sd: 0.75+ major, 0.5+ noticeable", () => {
    // Raynaud, Dec 2026: rebounds 8 projected against a book's 4.5, sd ~2.3
    expect(lineGap(8, 4.5, 2.3)).toBe("major");
    expect(lineGap(2.5, 1.5, 1.6)).toBe("noticeable");
    expect(lineGap(1.9, 1.5, 1.6)).toBe(null);
  });
  it("sd from an upper bound, and from a pick's own gap", () => {
    expect(sdFromBounds(8, 10.3)).toBeCloseTo(2.3);
    expect(sdFromBounds(8, null)).toBe(null);
    expect(pickSd({ projected: 8, line: 4.5, gap_sds: 1.52 })).toBeCloseTo(2.3, 1);
    expect(pickSd({ projected: 8, line: 4.5, gap_sds: 0 })).toBe(null);
  });
  it("no posted line, no flag", () => {
    expect(lineGap(30, null)).toBe(null);
  });
});

describe("LineGapNotice", () => {
  afterEach(cleanup);
  it("says it plainly", () => {
    render(<LineGapNotice projected={30} postedLine={75} />);
    expect(screen.getByTestId("line-gap").textContent).toContain(COPY.lineGap.major);
    expect(COPY.lineGap.major).toBe("There's a major gap between the projection and the posted line. Pick with caution.");
  });
  it("noticeable wording", () => {
    render(<LineGapNotice projected={70} postedLine={100} compact />);
    expect(screen.getByTestId("line-gap").textContent).toBe(`!${COPY.lineGap.noticeable}`);
  });
  it("a small line flags with an sd", () => {
    render(<LineGapNotice projected={8} postedLine={4.5} sd={2.3} compact />);
    expect(screen.getByTestId("line-gap").textContent).toBe(`!${COPY.lineGap.major}`);
  });
  it("renders nothing when close", () => {
    const { container } = render(<LineGapNotice projected={98} postedLine={100} />);
    expect(container.textContent).toBe("");
  });
});
