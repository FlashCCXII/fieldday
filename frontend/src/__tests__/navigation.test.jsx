// @vitest-environment jsdom
//
// Back behaviour (utils/navigation.js, components/layout/ScrollManager.jsx):
//   Top Picks -> player -> Back      returns to Top Picks, same filters, same scroll
//   Home -> game -> Back             returns Home
//   Players -> game -> Back          returns to Players
//   game opened directly -> Back     lands on Top Picks, inside the app
// Stub pages use the same hooks the real game screen does, so these test the
// mechanism without the API.
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { BrowserRouter, Link, Route, Routes, useLocation } from "react-router-dom";

import ScrollManager from "../components/layout/ScrollManager.jsx";
import { useBackLink, useEnsureBackTarget } from "../utils/navigation.js";

function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search}</p>;
}

function Page({ name, to }) {
  return (
    <div>
      <h1>{name}</h1>
      <Link to={to}>open game</Link>
    </div>
  );
}

function Game() {
  useEnsureBackTarget("/picks");
  const back = useBackLink("/picks");
  return (
    <div>
      <h1>GAME</h1>
      <Link to={back.to} onClick={back.onClick}>Back</Link>
    </div>
  );
}

function App() {
  return (
    <BrowserRouter>
      <ScrollManager />
      <Where />
      <Routes>
        <Route path="/" element={<Page name="HOME" to="/matchups/nhl/5" />} />
        <Route path="/picks" element={<Page name="PICKS" to="/matchups/nhl/5?player=7" />} />
        <Route path="/players" element={<Page name="PLAYERS" to="/matchups/nhl/5" />} />
        <Route path="/matchups/:league/:gameId" element={<Game />} />
      </Routes>
    </BrowserRouter>
  );
}

const where = () => screen.getByTestId("where").textContent;

beforeEach(() => {
  window.scrollTo = vi.fn((x, y) => { window.scrollY = y; });
  Object.defineProperty(window, "scrollY", { value: 0, writable: true, configurable: true });
  Object.defineProperty(document.documentElement, "scrollHeight", { value: 5000, configurable: true });
});
afterEach(() => { cleanup(); window.history.replaceState(null, "", "/"); });

function start(url) {
  // A fresh tab: the URL is the first history entry React Router sees.
  window.history.replaceState(null, "", url);
  render(<App />);
}

describe("Back", () => {
  it("Top Picks -> player -> in-app Back keeps filters and scroll", async () => {
    start("/picks?sport=nhl&side=OVER&sort=gap");
    expect(screen.getByRole("heading").textContent).toBe("PICKS");
    act(() => { window.scrollY = 800; window.dispatchEvent(new Event("scroll")); });
    fireEvent.click(screen.getByText("open game"));
    await screen.findByText("GAME");
    expect(where()).toBe("/matchups/nhl/5?player=7");
    fireEvent.click(screen.getByText("Back"));
    await screen.findByText("PICKS");
    expect(where()).toBe("/picks?sport=nhl&side=OVER&sort=gap");
    await waitFor(() => expect(window.scrollTo).toHaveBeenLastCalledWith(0, 800));
  });

  it("browser Back from the game also returns to Top Picks", async () => {
    start("/picks?side=UNDER");
    fireEvent.click(screen.getByText("open game"));
    await screen.findByText("GAME");
    act(() => window.history.back());
    await screen.findByText("PICKS");
    expect(where()).toBe("/picks?side=UNDER");
  });

  it("Home -> game -> Back returns Home", async () => {
    start("/");
    fireEvent.click(screen.getByText("open game"));
    await screen.findByText("GAME");
    fireEvent.click(screen.getByText("Back"));
    await screen.findByText("HOME");
  });

  it("Players -> game -> Back returns to Players", async () => {
    start("/players");
    fireEvent.click(screen.getByText("open game"));
    await screen.findByText("GAME");
    act(() => window.history.back());
    await screen.findByText("PLAYERS");
  });

  it("a game opened directly: Back stays in the app, on Top Picks", async () => {
    start("/matchups/nhl/5");
    await screen.findByText("GAME");
    expect(where()).toBe("/matchups/nhl/5");
    act(() => window.history.back());
    await screen.findByText("PICKS");
    expect(where()).toBe("/picks");
  });

  it("a game opened directly: the on-page Back links to Top Picks", async () => {
    start("/matchups/nhl/5");
    await screen.findByText("GAME");
    fireEvent.click(screen.getByText("Back"));
    await screen.findByText("PICKS");
  });
});
