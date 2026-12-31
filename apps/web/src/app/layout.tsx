import type { ReactNode } from "react";
import { CookieNotice } from "../components/CookieNotice.tsx";
import { VisitCounter } from "../components/VisitCounter.tsx";
import { fontVariables } from "./fonts/fonts.ts";
import "./globals.css";
import "./system.css";

export const metadata = {
  title: "Fotosho",
  description: "Race photos for published marathon events.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={fontVariables}>
      <body>{children}<CookieNotice /><VisitCounter /></body>
    </html>
  );
}
