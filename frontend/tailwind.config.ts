import type { Config } from "tailwindcss";

export default {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-inter)", "ui-sans-serif", "system-ui", "sans-serif"],
      },
      colors: {
        // variáveis em app/globals.css: o tema muda pelo tipo do Pokémon favorito (data-accent no <html>)
        accent: Object.fromEntries([50, 100, 400, 500, 600, 700].map((k) => [k, `rgb(var(--accent-${k}) / <alpha-value>)`])),
      },
      aspectRatio: { card: "63 / 88" },
      boxShadow: {
        card: "0 1px 2px rgb(0 0 0 / 0.06), 0 4px 12px -2px rgb(0 0 0 / 0.08)",
        pop: "0 10px 40px -10px rgb(0 0 0 / 0.35)",
      },
      keyframes: {
        "slide-in": { from: { transform: "translateX(100%)" }, to: { transform: "translateX(0)" } },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        "pop-in": { from: { opacity: "0", transform: "scale(.97) translateY(4px)" }, to: { opacity: "1", transform: "none" } },
      },
      animation: {
        "slide-in": "slide-in .22s cubic-bezier(.2,.8,.2,1)",
        "fade-in": "fade-in .15s ease-out",
        "pop-in": "pop-in .16s ease-out",
      },
    },
  },
  plugins: [],
} satisfies Config;
