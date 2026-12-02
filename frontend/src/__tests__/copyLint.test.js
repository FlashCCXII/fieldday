// Item 25d: keep the copy plain. Three checks, so wording can't drift back:
//
//  1. Banned phrases (item 25a) nowhere in user-facing text - string literals
//     and JSX text across src/, legal pages exempt (they need legal words).
//  2. The copy module (src/copy) reads at about a 6th-grade level: short
//     sentences, common words, no semicolons or " - " joining clauses.
//  3. Template functions produce exactly these strings (a wording change is
//     a deliberate diff here, not an accident).
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { COPY, GLOSSARY, pickTitle } from "../copy/index.js";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const EXEMPT_DIRS = ["__tests__", join("pages", "legal")];
const EXEMPT_FILES = ["DesignSystemPage.jsx", "projections.js"];

export const BANNED = [
  /\bwe lean\b/i, /\bestimates?\b/i, /treated as independent/i, /highest[- ]likelihood/i, /balanced style/i,
  /\bregress/i, /\blikelihood\b/i, /near guarantee/i, /\blegs?\b/i, /\blately\b/i,
];
// Identifiers and keys that contain a banned word but aren't copy.
const NOT_COPY = /^[\w.:/-]+$|^[a-z]+([A-Z][a-z]+)+$/;

function files(dir) {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    if (statSync(p).isDirectory()) return EXEMPT_DIRS.some((d) => p.endsWith(d)) ? [] : files(p);
    return /\.(jsx?|tsx?)$/.test(f) && !EXEMPT_FILES.includes(f) ? [p] : [];
  });
}

function stripExpressions(t) {
  let out = "", depth = 0;
  for (let i = 0; i < t.length; i += 1) {
    if (t[i] === "$" && t[i + 1] === "{") { depth += 1; i += 1; continue; }
    if (depth && t[i] === "{") depth += 1;
    else if (depth && t[i] === "}") depth -= 1;
    else if (!depth) out += t[i];
  }
  return out;
}

function copyIn(src) {
  const code = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");
  const out = [];
  for (const m of code.matchAll(/"([^"\n]*)"|'([^'\n]*)'|`([^`]*)`/g)) out.push(stripExpressions(m[1] ?? m[2] ?? m[3]));
  for (const m of code.matchAll(/>([^<>{}]+)</g)) if (!/===|=>|\);|\[\w+\]|\?\s*\(|\)\s*:|&&/.test(m[1])) out.push(m[1]);
  return out.map((s) => s.trim()).filter((s) => s && !NOT_COPY.test(s) && /\s/.test(s));
}

// --- readability ------------------------------------------------------------------
function syllables(word) {
  const w = word.toLowerCase().replace(/[^a-z]/g, "");
  if (!w) return 0;
  if (w.length <= 3) return 1;
  const groups = w.replace(/(?:[^laeiouy]es|ed|[^laeiouy]e)$/, "").replace(/^y/, "").match(/[aeiouy]{1,2}/g);
  return Math.max(1, groups ? groups.length : 1);
}

/** Flesch-Kincaid grade level. */
export function grade(text) {
  const sentences = Math.max(1, (text.match(/[.!?]+(\s|$)/g) || []).length);
  const words = text.split(/\s+/).filter((w) => /[a-z]/i.test(w));
  if (!words.length) return 0;
  const syl = words.reduce((n, w) => n + syllables(w), 0);
  return 0.39 * (words.length / sentences) + 11.8 * (syl / words.length) - 15.59;
}

// Sample arguments so template functions can be read as text.
const SAMPLE = [3, 6, "pending"];
function copyStrings(obj, path = "") {
  return Object.entries(obj).flatMap(([k, v]) => {
    const p = path ? `${path}.${k}` : k;
    if (typeof v === "string") return [[p, v]];
    if (typeof v === "function") {
      try {
        const out = v.length === 1 && /\{/.test(String(v).split("=>")[0])
          ? v({ n: 12, avg: 64, hit: 58, won: 5, lost: 3, push: 1 })
          : v(...SAMPLE);
        return typeof out === "string" ? [[p, out]] : [];
      } catch {
        return [];
      }
    }
    return v && typeof v === "object" ? copyStrings(v, p) : [];
  });
}
// Names, units and terms that can't be shorter.
const GRADE_ALLOW = new Set(["glossary.calibration.label"]);

describe("copy lint (25d)", () => {
  it("no banned phrases in user-facing text", () => {
    const hits = [];
    for (const f of files(ROOT)) {
      for (const s of copyIn(readFileSync(f, "utf8"))) {
        if (BANNED.some((r) => r.test(s))) hits.push(`${f.replace(ROOT, "src")}: ${s.slice(0, 90)}`);
      }
    }
    expect(hits).toEqual([]);
  });

  it("copy module: short sentences, no semicolons or dash-joined clauses", () => {
    const bad = [];
    for (const [p, s] of [...copyStrings(COPY), ...copyStrings(GLOSSARY, "glossary")]) {
      if (s.includes(";")) bad.push(`${p}: semicolon`);
      if (/\w - \w/.test(s)) bad.push(`${p}: " - " joins clauses`);
      for (const sentence of s.split(/[.!?]+\s/)) {
        const n = sentence.split(/\s+/).filter(Boolean).length;
        if (n > 14) bad.push(`${p}: ${n}-word sentence`);
      }
    }
    expect(bad).toEqual([]);
  });

  it("copy module reads at about grade 6", () => {
    const rows = [...copyStrings(COPY), ...copyStrings(GLOSSARY, "glossary")]
      .filter(([p, s]) => !GRADE_ALLOW.has(p) && s.split(/\s+/).length >= 6);
    const scores = rows.map(([p, s]) => [p, grade(s)]);
    const tooHard = scores.filter(([, g]) => g > 8).map(([p, g]) => `${p}: grade ${g.toFixed(1)}`);
    const avg = scores.reduce((a, [, g]) => a + g, 0) / Math.max(1, scores.length);
    expect(tooHard).toEqual([]);
    expect(avg).toBeLessThanOrEqual(6);
  });
});

describe("copy templates (25d snapshots)", () => {
  it("Playbook result lines", () => {
    expect(COPY.playbook.avgChance(74)).toBe("Average chance per pick: 74%");
    expect(COPY.playbook.expected(4.3, 6)).toBe("We expect about 4 of 6 to hit");
    expect(COPY.playbook.allHit(21.7, 6)).toBe("Chance all 6 hit: 21.7%");
    expect(COPY.playbook.games(12, 12)).toBe("Games: All 12");
    expect(COPY.playbook.games(9, 12)).toBe("Games: 9 of 12");
    expect(COPY.playbook.stats(0)).toBe("Stats: All");
    expect(COPY.playbook.tooFew(3, 6, "lower the minimum chance")).toBe("Only 3 of 6 picks fit. To get more: lower the minimum chance.");
  });

  it("pick title and stat strip words", () => {
    expect(pickTitle({ player_name: "Anthony Black", direction: "UNDER", line: 4, statLabel: "Assists", probability: 79 }))
      .toBe("Anthony Black · Under 4 assists · 79% chance");
    expect([COPY.strip.averaging, COPY.strip.expected, COPY.strip.line]).toEqual(["Averaging", "Projected", "Line"]);
    expect(GLOSSARY.line.help).toBe("The number to beat.");
  });

  it("the grade function behaves", () => {
    expect(grade("The cat sat on the mat.")).toBeLessThan(2);
    expect(grade("Probabilistic calibration necessitates comprehensive longitudinal evaluation methodologies.")).toBeGreaterThan(12);
  });
});
