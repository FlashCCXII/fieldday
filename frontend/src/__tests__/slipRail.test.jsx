// @vitest-environment jsdom
//
// The wide-screen slip rail (components/slip/useSlipRail.js): hidden while the
// slip is empty, collapsible with picks, and the first pick always opens it.
import { afterEach, describe, expect, it } from "vitest";
import { act, renderHook } from "@testing-library/react";

import { useSlipRail } from "../components/slip/useSlipRail.js";

afterEach(() => window.localStorage.clear());

describe("slip rail", () => {
  it("is hidden with an empty slip and opens with picks", () => {
    const { result, rerender } = renderHook(({ n }) => useSlipRail(n), { initialProps: { n: 0 } });
    expect(result.current.state).toBe("hidden");
    rerender({ n: 2 });
    expect(result.current.state).toBe("open");
  });

  it("collapses and expands, and remembers the choice", () => {
    const { result } = renderHook(() => useSlipRail(3));
    act(() => result.current.collapse());
    expect(result.current.state).toBe("collapsed");
    expect(window.localStorage.getItem("fieldday-slip-rail")).toBe("collapsed");
    act(() => result.current.expand());
    expect(result.current.state).toBe("open");
  });

  it("the first pick reopens a collapsed rail; more picks don't", () => {
    window.localStorage.setItem("fieldday-slip-rail", "collapsed");
    const { result, rerender } = renderHook(({ n }) => useSlipRail(n), { initialProps: { n: 2 } });
    expect(result.current.state).toBe("collapsed");
    rerender({ n: 3 });
    expect(result.current.state).toBe("collapsed");
    rerender({ n: 0 });
    rerender({ n: 1 });
    expect(result.current.state).toBe("open");
  });
});
