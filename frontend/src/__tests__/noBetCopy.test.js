// Item 23a acceptance: no user-visible "bet"/"bets"/"bettor" in the app's
// copy. Scans string literals and JSX text (comments stripped). Internal
// names - hooks, API paths, query keys - aren't copy and are skipped.
// Intentional exceptions: the legal/responsible-gaming pages (they're about
// betting itself) and sportsbook brand names.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const EXEMPT_DIRS = ["__tests__", join("pages", "legal")];
const EXEMPT_FILES = ["books.js", "DesignSystemPage.jsx", "projections.js"];  // last: console only
const WORD = /\b(bets?|bettors?|betting)\b/i;
// Not copy: API paths, query keys, identifiers, CSS.
const NOT_COPY = /^(\/|bets$|bets\/|.*\.(js|jsx)$)|^[a-z]+([A-Z][a-z]+)+$|^[\w.-]+$/;
// Copy that may keep the word (disclaimers about betting itself).
const ALLOWED = [/betting advice/i, /theScore Bet|ESPN Bet/, /Bet responsibly/];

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
  for (const m of code.matchAll(/"([^"\n]*)"|'([^'\n]*)'|`([^`]*)`/g)) {
    out.push(stripExpressions(m[1] ?? m[2] ?? m[3]));               // ${expr} is code
  }
  for (const m of code.matchAll(/>([^<>{}]+)</g)) {
    if (!/===|=>|\);|\[\w+\]/.test(m[1])) out.push(m[1]);           // JSX text, not code
  }
  return out.map((s) => s.trim()).filter(Boolean);
}

describe("Picks wording (23a)", () => {
  it("no user-visible 'bet' outside the exceptions", () => {
    const hits = [];
    for (const f of files(ROOT)) {
      for (const s of copyIn(readFileSync(f, "utf8"))) {
        if (!WORD.test(s) || NOT_COPY.test(s) || ALLOWED.some((r) => r.test(s))) continue;
        hits.push(`${f.replace(ROOT, "src")}: ${s.slice(0, 80)}`);
      }
    }
    expect(hits).toEqual([]);
  });
});
