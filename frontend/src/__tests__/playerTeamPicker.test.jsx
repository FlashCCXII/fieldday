// @vitest-environment jsdom
//
// Playbook's Players & teams dialog: search keeps focus while typing, include
// and exclude are exclusive, chips summarise and remove, teams tab works.
import React, { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import PlayerTeamPicker from "../components/playbook/PlayerTeamPicker.jsx";

afterEach(cleanup);

const POOL = [
  { league: "nba", player_id: 1, player_name: "Luka Doncic", team_abbr: "LAL" },
  { league: "nba", player_id: 2, player_name: "Jalen Brunson", team_abbr: "NYK" },
  { league: "nhl", player_id: 9, player_name: "Jason Robertson", team_abbr: "DAL" },
];
const LEAGUES = [{ id: "nba", short_name: "NBA" }, { id: "nhl", short_name: "NHL" }];
const EMPTY = { sports: [], must_players: [], never_players: [], include_teams: [], exclude_teams: [] };

function Harness() {
  const [f, setF] = useState(EMPTY);
  return <PlayerTeamPicker f={f} set={(p) => setF((c) => ({ ...c, ...p }))} pool={POOL} leagues={LEAGUES} />;
}

describe("Players & teams picker", () => {
  it("opens a dialog; typing filters and keeps focus", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /players & teams/i }));
    const box = screen.getByLabelText("Search players");
    box.focus();
    fireEvent.change(box, { target: { value: "lu" } });
    fireEvent.change(screen.getByLabelText("Search players"), { target: { value: "luk" } });
    expect(document.activeElement).toBe(screen.getByLabelText("Search players"));
    expect(screen.getByText("Luka Doncic")).toBeTruthy();
    expect(screen.queryByText("Jalen Brunson")).toBeNull();
  });

  it("include and exclude are exclusive, and chips summarise", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /players & teams/i }));
    fireEvent.click(screen.getByLabelText("Include Luka Doncic"));
    expect(screen.getByLabelText("Include Luka Doncic").checked).toBe(true);
    fireEvent.click(screen.getByLabelText("Exclude Luka Doncic"));
    expect(screen.getByLabelText("Include Luka Doncic").checked).toBe(false);
    expect(screen.getByLabelText("Exclude Luka Doncic").checked).toBe(true);
    fireEvent.click(screen.getByRole("tab", { name: /teams/i }));
    fireEvent.click(screen.getByLabelText("Only DAL"));
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.getByRole("button", { name: /players & teams \(2\)/i })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /remove only: dal/i }));
    expect(screen.getByRole("button", { name: /players & teams \(1\)/i })).toBeTruthy();
  });
});
