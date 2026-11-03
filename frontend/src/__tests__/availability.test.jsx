// @vitest-environment jsdom
//
// Item 27d: status pills read the same everywhere; "Waiting on news" marks
// picks held back until a status settles.
import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

import AvailabilityTag from "../components/data/AvailabilityTag.jsx";
import { tone } from "../utils/availability.js";

afterEach(cleanup);

describe("availability (27d)", () => {
  it("maps every source's words to out / uncertain / info", () => {
    expect(["Out", "Out last week", "Doubtful", "60-Day-IL", "Questionable", "Day-to-day", "Probable"].map(tone))
      .toEqual(["out", "out", "out", "out", "uncertain", "uncertain", "info"]);
  });

  it("shows the status, and 'Waiting on news' when asked", () => {
    render(<AvailabilityTag status="Questionable" waiting />);
    expect(screen.getByText(/Questionable/)).toBeTruthy();
    expect(screen.getByText(/Waiting on news/)).toBeTruthy();
  });

  it("renders nothing without a status", () => {
    const { container } = render(<AvailabilityTag status={null} />);
    expect(container.innerHTML).toBe("");
  });
});
