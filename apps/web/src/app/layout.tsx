import type { ReactNode } from "react";
import "./globals.css";

export const metadata = {
  title: "Marathon Photo",
  description: "Race photos for published marathon events.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
