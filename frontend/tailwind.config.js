/** @type {import('tailwindcss').Config} */

// Colors are driven by CSS custom properties defined in src/styles/globals.css.
// Each var holds a space-separated RGB triplet (e.g. "9 9 11") rather than a hex
// string, so Tailwind's alpha modifiers still work: `bg-accent/10`, `border-line/50`.
const withAlpha = (variable) => `rgb(var(${variable}) / <alpha-value>)`;

export default {
  darkMode: "class",
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Surfaces
        canvas: withAlpha("--fd-canvas"),
        surface: withAlpha("--fd-surface"),
        elevated: withAlpha("--fd-elevated"),
        // Borders
        line: withAlpha("--fd-line"),
        "line-strong": withAlpha("--fd-line-strong"),
        // Text
        content: withAlpha("--fd-content"),
        muted: withAlpha("--fd-muted"),
        subtle: withAlpha("--fd-subtle"),
        // Brand accent - navigation and selection only, never data meaning
        accent: withAlpha("--fd-accent"),
        "accent-hover": withAlpha("--fd-accent-hover"),
        "accent-fg": withAlpha("--fd-accent-fg"),
        // Use for accent-colored *text/icons*; `accent` is tuned as a fill
        // and doesn't clear 4.5:1 as a foreground.
        "accent-text": withAlpha("--fd-accent-text"),
        // Semantic - reserved exclusively for data (over/under, boom/bust)
        positive: withAlpha("--fd-positive"),
        negative: withAlpha("--fd-negative"),
        warning: withAlpha("--fd-warning"),
      },
      fontFamily: {
        sans: ["'Inter Variable'", "Inter", "ui-sans-serif", "system-ui", "sans-serif"],
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem" }], // 11px - stat tile labels
      },
      borderRadius: {
        card: "0.625rem",
      },
      keyframes: {
        "fade-in": {
          from: { opacity: "0", transform: "translateY(4px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
      },
      animation: {
        // Previously referenced in JSX but never defined, so it silently did nothing.
        "fade-in": "fade-in 180ms ease-out",
        shimmer: "shimmer 1.6s infinite",
      },
    },
  },
  plugins: [],
};
