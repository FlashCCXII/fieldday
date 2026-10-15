// @vitest-environment jsdom
//
// Launch step 5: a signed-in account that hasn't confirmed it's 18+ is asked
// once (components/AgeGate.jsx); confirmed accounts and visitors never see it.
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const state = { profile: null };
const logout = vi.fn();
const post = vi.fn(async () => ({ age_confirmed: true }));

vi.mock("../hooks/useSocial.js", () => ({ useMyProfile: () => ({ data: state.profile }) }));
vi.mock("../contexts/AuthContext.jsx", () => ({ useAuth: () => ({ token: "t", logout }) }));
vi.mock("../services/api.js", () => ({ api: { post: (...a) => post(...a) } }));

import AgeGate from "../components/AgeGate.jsx";

function show(profile) {
  state.profile = profile;
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <AgeGate />
    </QueryClientProvider>
  );
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("AgeGate", () => {
  it("stays hidden for visitors and for confirmed accounts", () => {
    show(null);
    expect(screen.queryByRole("dialog")).toBeNull();
    cleanup();
    show({ age_confirmed: true, min_age: 18 });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("asks an unconfirmed account, and Continue needs the box ticked", async () => {
    show({ age_confirmed: false, min_age: 18 });
    expect(screen.getByRole("dialog")).toBeTruthy();
    const go = screen.getByRole("button", { name: "Continue" });
    expect(go.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("I'm 18 or older"));
    fireEvent.click(go);
    await waitFor(() => expect(post).toHaveBeenCalledWith("/me/age-confirmation", { confirmed: true }, "t"));
  });

  it("Sign out is the way out", () => {
    show({ age_confirmed: false, min_age: 18 });
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(logout).toHaveBeenCalled();
  });
});
