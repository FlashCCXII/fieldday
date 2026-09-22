/** @type {import('tailwindcss').Config} */

// Colours are CSS custom properties defined in src/styles/globals.css, where
// the palette is documented. Each holds an RGB triplet so alpha modifiers work
// (`bg-accent/10`). See docs/DESIGN-SYSTEM.md.
const withAlpha = (variable) => `rgb(var(${variable}) / <alpha-value>)`;

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        // Ink - surfaces, lines, text
        canvas: withAlpha("--fd-canvas"),
        surface: withAlpha("--fd-surface"),
        elevated: withAlpha("--fd-elevated"),
        line: withAlpha("--fd-line"),
        "line-strong": withAlpha("--fd-line-strong"),
        content: withAlpha("--fd-content"),
        muted: withAlpha("--fd-muted"),
        subtle: withAlpha("--fd-subtle"),
        // Brand - navigation, selection, primary action. Never data meaning.
        accent: withAlpha("--fd-accent"),
        "accent-hover": withAlpha("--fd-accent-hover"),
        "accent-fg": withAlpha("--fd-accent-fg"),
        "accent-text": withAlpha("--fd-accent-text"),
        "brand-bright": withAlpha("--fd-brand-bright"),
        blush: withAlpha("--fd-blush"),
        // Direction - which side of a line
        over: withAlpha("--fd-over"),
        under: withAlpha("--fd-under"),
        // Outcome - what happened
        positive: withAlpha("--fd-positive"),
        negative: withAlpha("--fd-negative"),
        warning: withAlpha("--fd-warning"),
      },
      fontFamily: {
        sans: ["'Inter Variable'", "Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        // Headings and the numbers people bet on. Condensed, so a stat and its
        // label fit side by side on a phone.
        display: ["'Barlow Condensed'", "'Arial Narrow'", "ui-sans-serif", "sans-serif"],
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem" }],
        // Display (Barlow Condensed)
        "display-sm": ["1.125rem", { lineHeight: "1.25rem", fontWeight: "700" }],
        "display-md": ["1.5rem", { lineHeight: "1.75rem", fontWeight: "700" }],
        "display-lg": ["2rem", { lineHeight: "2.25rem", fontWeight: "700" }],
        "display-xl": ["2.75rem", { lineHeight: "2.875rem", fontWeight: "700" }],
        // Stats (Barlow Condensed, tabular)
        "stat-md": ["1.375rem", { lineHeight: "1.5rem", fontWeight: "700" }],
        "stat-lg": ["2rem", { lineHeight: "2rem", fontWeight: "700" }],
        "stat-xl": ["2.75rem", { lineHeight: "2.75rem", fontWeight: "700" }],
      },
      borderRadius: {
        card: "0.75rem",
      },
      // Tailwind's opacity scale skips 12, and a class it doesn't recognise is
      // dropped SILENTLY: `bg-positive/12` produced no CSS at all, so every
      // tinted badge in the app rendered with no background until Sept 2026.
      // 12% is the design system's standard tint (docs/DESIGN-SYSTEM.md).
      opacity: {
        12: "0.12",
      },
      keyframes: {
        "fade-in": {
          from: { opacity: "0", transform: "translateY(4px)" },
          to: { opacity: "1", transform: "translateY(0)" },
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
        "fade-in": "fade-in 180ms ease-out",
        "slide-up": "slide-up 220ms cubic-bezier(0.2, 0.8, 0.2, 1)",
        shimmer: "shimmer 1.6s infinite",
      },
    },
  },
  plugins: [],
};
