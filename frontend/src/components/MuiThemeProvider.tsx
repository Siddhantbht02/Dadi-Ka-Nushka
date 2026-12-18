"use client";

import { CssBaseline, ThemeProvider, createTheme } from "@mui/material";

const theme = createTheme({
  palette: {
    mode: "light",
    primary: {
      main: "#2a1e17",
      contrastText: "#fffdf8",
    },
    secondary: {
      main: "#c25934",
      light: "#ffedd5",
      dark: "#9a3412",
    },
    warning: {
      main: "#d97706",
      light: "#fef3c7",
      dark: "#b45309",
    },
    success: {
      main: "#1e7a4c",
      dark: "#166534",
      contrastText: "#ffffff",
    },
    background: {
      default: "#faf6ee",
      paper: "#fffdf8",
    },
    text: {
      primary: "#2a1e17",
      secondary: "#7d6b5d",
    },
    divider: "rgba(120, 74, 38, 0.12)",
  },
  shape: {
    borderRadius: 20,
  },
  typography: {
    fontFamily: "var(--font-sans), system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
    h4: {
      fontFamily: "var(--font-serif), Georgia, serif",
    },
    h5: {
      fontFamily: "var(--font-serif), Georgia, serif",
    },
    h6: {
      fontFamily: "var(--font-serif), Georgia, serif",
    },
    button: {
      textTransform: "none",
      fontWeight: 600,
    },
  },
  components: {
    MuiButton: {
      styleOverrides: {
        root: {
          borderRadius: 9999,
          boxShadow: "none",
        },
      },
    },
    MuiCard: {
      styleOverrides: {
        root: {
          borderRadius: 24,
          backgroundColor: "#fffdf8",
          boxShadow: "0 4px 18px rgba(42, 30, 23, 0.05)",
          border: "1px solid rgba(120, 74, 38, 0.12)",
        },
      },
    },
    MuiChip: {
      styleOverrides: {
        root: {
          borderRadius: 9999,
          fontWeight: 600,
        },
      },
    },
  },
});

export function MuiThemeProvider({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      {children}
    </ThemeProvider>
  );
}
