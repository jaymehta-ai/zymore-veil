/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Google Sans"', '"Segoe UI"', "system-ui", "sans-serif"],
        mono: ['"Google Sans Code"', '"Cascadia Code"', "Consolas", "monospace"],
      },
      colors: {
        shell: "var(--shell)",
        surface: "var(--surface)",
        card: "var(--card)",
        composer: "var(--composer)",
        ink: "var(--ink)",
        ink2: "var(--ink-2)",
        muted: "var(--muted)",
        line: "var(--line)",
        "line-strong": "var(--line-strong)",
      },
    },
  },
  plugins: [],
};
