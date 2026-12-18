import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        saffron: {
          50: "#fff9ed",
          100: "#fff0d4",
          500: "#f59e0b",
          600: "#d97706",
          700: "#b45309",
        },
        terracotta: {
          600: "#c2410c",
          700: "#9a3412",
        },
      },
    },
  },
  plugins: [],
};

export default config;
