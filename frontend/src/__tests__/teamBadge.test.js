// Team badges keep their team colours and stay readable (DESIGN.md, "Color").
import { describe, expect, it } from "vitest";
import { badgeColors, contrast } from "../utils/color.js";

describe("badgeColors", () => {
  it("keeps a colour that already reads, with the better text", () => {
    expect(badgeColors("#0B2265")).toEqual({ fill: "#0B2265", text: "#FFFFFF", edge: false });
    expect(badgeColors("#FFB612").text).toBe("#14161A");
  });

  it("darkens a mid colour until white reaches 4.5:1 (Panthers blue)", () => {
    const b = badgeColors("#0085CA");
    expect(b.fill).not.toBe("#0085CA");
    expect(b.text).toBe("#FFFFFF");
    expect(contrast(b.fill, b.text)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(b.fill, "#0085CA")).toBeLessThan(1.3);   // still the team's blue
  });

  it("gives white and black badges an edge", () => {
    expect(badgeColors("#FFFFFF")).toMatchObject({ text: "#14161A", edge: true });
    expect(badgeColors("#000000")).toMatchObject({ text: "#FFFFFF", edge: true });
  });

  it("every text it picks clears AA", () => {
    for (const c of ["#E31837", "#FB4F14", "#00B2A9", "#69BE28", "#C60C30", "#007A33", "#F58426", "#5A2D81"]) {
      const b = badgeColors(c);
      expect(contrast(b.fill, b.text)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("returns null for a missing colour", () => {
    expect(badgeColors(null)).toBeNull();
  });
});
