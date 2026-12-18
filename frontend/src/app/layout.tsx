import type { Metadata } from "next";
import { Kalam, Playfair_Display, Plus_Jakarta_Sans } from "next/font/google";
import { MuiThemeProvider } from "@/components/MuiThemeProvider";
import "./globals.css";

const plusJakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
});

const playfair = Playfair_Display({
  subsets: ["latin"],
  variable: "--font-serif",
  display: "swap",
});

const kalam = Kalam({
  subsets: ["latin", "devanagari"],
  weight: ["400", "700"],
  variable: "--font-hand",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Dadi Ka Nuskha — Ghar Ki Rasoi, Preserved by AI",
  description:
    "Transform unscripted family cooking videos into visual-first cook-along recipes with live pan verification.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${plusJakarta.variable} ${playfair.variable} ${kalam.variable}`}>
      <body>
        <MuiThemeProvider>{children}</MuiThemeProvider>
      </body>
    </html>
  );
}
