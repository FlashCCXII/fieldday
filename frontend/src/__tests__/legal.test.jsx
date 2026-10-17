// @vitest-environment jsdom
//
// Launch step 6: the legal pages render, name the operator and the age rule,
// carry the current helpline, and the footer links them from every page.
import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import TermsPage from "../pages/legal/TermsPage.jsx";
import PrivacyPage from "../pages/legal/PrivacyPage.jsx";
import ResponsibleGamingPage from "../pages/legal/ResponsibleGamingPage.jsx";
import SiteFooter from "../components/layout/SiteFooter.jsx";
import { OPERATOR } from "../config/legal.js";

const show = (el) => render(<MemoryRouter>{el}</MemoryRouter>);
afterEach(cleanup);

describe("legal pages", () => {
  it("Terms: operator, not a sportsbook, 18+", () => {
    show(<TermsPage />);
    expect(screen.getByText(/These terms are an agreement/).textContent).toContain(OPERATOR);
    expect(screen.getByText(/is not a sportsbook/)).toBeTruthy();
    expect(screen.getByText(/at least 18 to create an account/)).toBeTruthy();
  });

  it("Privacy: no selling, and export/delete in Settings", () => {
    show(<PrivacyPage />);
    expect(screen.getByText(/don't sell your personal information/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Settings" }).getAttribute("href")).toBe("/settings");
  });

  it("Responsible gaming: the current national helpline, callable", () => {
    show(<ResponsibleGamingPage />);
    const link = screen.getByRole("link", { name: "1-800-MY-RESET" });
    expect(link.getAttribute("href")).toBe("tel:+18006973738");
  });

  it("footer links every legal page and says no wagers", () => {
    show(<SiteFooter />);
    for (const [name, href] of [["Terms", "/terms"], ["Privacy", "/privacy"], ["Responsible gaming", "/responsible-gaming"]]) {
      expect(screen.getByRole("link", { name }).getAttribute("href")).toBe(href);
    }
    expect(screen.getByText(/accepts no wagers/)).toBeTruthy();
    // football-data.org's terms require this exact credit.
    expect(screen.getByText(/Football data provided by the Football-Data.org API/)).toBeTruthy();
  });
});
