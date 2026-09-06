import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0c0d0b",
        paper: "#e8e2d6",
        mute: "#8a8478",
        line: "#2a2c26",
        amber: "#d4a017",
        moss: "#7d9a6a",
        rust: "#c45c3e",
      },
      fontFamily: {
        sans: ["'IBM Plex Sans'", "ui-sans-serif", "system-ui"],
        mono: ["'IBM Plex Mono'", "ui-monospace", "monospace"],
      },
      keyframes: {
        "caption-scan": {
          "0%": { transform: "translateY(-100%)", opacity: "0" },
          "20%": { opacity: "1" },
          "100%": { transform: "translateY(220%)", opacity: "0" },
        },
        "eq-bar": {
          "0%, 100%": { transform: "scaleY(0.35)" },
          "50%": { transform: "scaleY(1)" },
        },
        "live-dot": {
          "0%, 100%": { opacity: "1", transform: "scale(1)" },
          "50%": { opacity: "0.35", transform: "scale(0.7)" },
        },
      },
      animation: {
        "caption-scan": "caption-scan 2.4s ease-in-out infinite",
        "eq-bar": "eq-bar 1.1s ease-in-out infinite",
        "live-dot": "live-dot 1.4s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};

export default config;
