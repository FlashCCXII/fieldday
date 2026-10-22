// @vitest-environment jsdom
//
// Item 23b regression: the line on a player's page is editable, a lines
// refresh never overwrites an edit, and a slip leg carries the edited value
// marked custom when it differs from the posted line.
import { describe, expect, it } from "vitest";
import { act, renderHook } from "@testing-library/react";

import { useEditableLine } from "../hooks/useEditableLine.js";

describe("useEditableLine", () => {
  it("follows the posted line until edited", () => {
    const { result, rerender } = renderHook((p) => useEditableLine(p),
      { initialProps: { posted: 24.5, fair: 23.0, resetKey: "a" } });
    expect(result.current.line).toBe("24.5");
    rerender({ posted: 25.5, fair: 23.0, resetKey: "a" });           // a lines refresh
    expect(result.current.line).toBe("25.5");
    expect(result.current.isCustom).toBe(false);
  });

  it("an edit survives a lines refresh and is marked custom", () => {
    const { result, rerender } = renderHook((p) => useEditableLine(p),
      { initialProps: { posted: 24.5, fair: 23.0, resetKey: "a" } });
    act(() => result.current.setLine("27.5"));
    rerender({ posted: 25.5, fair: 23.0, resetKey: "a" });
    expect(result.current.line).toBe("27.5");
    expect(result.current.value).toBe(27.5);
    expect(result.current.isCustom).toBe(true);
  });

  it("reset goes back to the posted line; a new player/market starts fresh", () => {
    const { result, rerender } = renderHook((p) => useEditableLine(p),
      { initialProps: { posted: 24.5, fair: null, resetKey: "a" } });
    act(() => result.current.setLine("30"));
    act(() => result.current.reset());
    expect(result.current.line).toBe("24.5");
    act(() => result.current.setLine("30"));
    rerender({ posted: 7.5, fair: null, resetKey: "b" });
    expect(result.current.line).toBe("7.5");
  });

  it("no posted line: our fair line, never 'custom'", () => {
    const { result } = renderHook(() => useEditableLine({ posted: null, fair: 12.5, resetKey: "a" }));
    expect(result.current.line).toBe("12.5");
    act(() => result.current.setLine("14"));
    expect(result.current.isCustom).toBe(false);
  });
});
