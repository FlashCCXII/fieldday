/** @type {import('tailwindcss').Config} */

// Colours are CSS custom properties defined in src/styles/globals.css. Each
// holds an RGB triplet so alpha modifiers work (`bg-accent/10`). DESIGN.md
// (repo root) is the source of truth.
const withAlpha = (variable) => `rgb(var(${variable}) / <alpha-value>)`;

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        // Paper and ink
        canvas: withAlpha("--fd-canvas"),
        surface: withAlpha("--fd-surface"),
        elevated: withAlpha("--fd-elevated"),
        line: withAlpha("--fd-line"),
        "line-strong": withAlpha("--fd-line-strong"),
        content: withAlpha("--fd-content"),
        muted: withAlpha("--fd-muted"),
        subtle: withAlpha("--fd-subtle"),
        // Rule Blue: links, the selected tab, focus, row numbers
        accent: withAlpha("--fd-accent"),
        "accent-hover": withAlpha("--fd-accent-hover"),
        "accent-fg": withAlpha("--fd-accent-fg"),
        "accent-text": withAlpha("--fd-accent-text"),
        "brand-bright": withAlpha("--fd-brand-bright"),
        blush: withAlpha("--fd-blush"),
        // The highlighter: a top play, nothing else
        highlight: withAlpha("--fd-highlight"),
        // Pens: direction, results, form
        over: withAlpha("--fd-over"),
        under: withAlpha("--fd-under"),
        positive: withAlpha("--fd-positive"),
        negative: withAlpha("--fd-negative"),
        hot: withAlpha("--fd-hot"),
        cold: withAlpha("--fd-cold"),
        warning: withAlpha("--fd-warning"),
      },
      fontFamily: {
        // Archivo, one variable face: narrow (width 90) in rows so a stat and
        // its label fit side by side on a phone, expanded and black for titles.
        sans: ["'Archivo Variable'", "Archivo", "ui-sans-serif", "system-ui", "sans-serif"],
        display: ["'Archivo Variable'", "Archivo", "'Arial Narrow'", "ui-sans-serif", "sans-serif"],
        // IBM Plex Mono: the numbers people bet on, tabular by design.
        mono: ["'IBM Plex Mono'", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem" }],
        // Display (Archivo)
        "display-sm": ["1.125rem", { lineHeight: "1.25rem", fontWeight: "700" }],
        "display-md": ["1.5rem", { lineHeight: "1.75rem", fontWeight: "700" }],
        "display-lg": ["2rem", { lineHeight: "2.25rem", fontWeight: "700" }],
        "display-xl": ["2.75rem", { lineHeight: "2.875rem", fontWeight: "700" }],
        // Stats (Plex Mono)
        "stat-md": ["1.375rem", { lineHeight: "1.5rem", fontWeight: "700" }],
        "stat-lg": ["2rem", { lineHeight: "2rem", fontWeight: "700" }],
        "stat-xl": ["2.75rem", { lineHeight: "2.75rem", fontWeight: "700" }],
      },
      // The sheet is square: 4px on buttons, inputs and the few boxes left.
      borderRadius: {
        card: "0.25rem",
      },
      boxShadow: {
        overlay: "var(--fd-shadow)",
      },
      // Tailwind's opacity scale skips 12, and a class it doesn't recognise is
      // dropped SILENTLY: `bg-positive/12` produced no CSS at all, so every
      // tinted badge in the app rendered with no background until Sept 2026.
      // 12% is the design system's standard tint (docs/DESIGN-SYSTEM.md).
      opacity: {
        12: "0.12",
      },
      keyframes: {
        // A cross-fade, nothing slides (DESIGN.md, "Motion").
        "fade-in": {
          from: { opacity: "0" },
          to: { opacity: "1" },
        },
        "slide-up": {
          from: { transform: "translateY(100%)" },
          to: { transform: "translateY(0)" },
        },
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
      },
      animation: {
        "fade-in": "fade-in 120ms ease-out",
        "slide-up": "slide-up 220ms cubic-bezier(0.2, 0.8, 0.2, 1)",
        shimmer: "shimmer 1.6s infinite",
      },
    },
  },
  plugins: [],
};
