import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { PageShell } from "@/features/shell/page-shell";

import "./globals.css";

export const metadata: Metadata = {
  title: { default: "N2Watch", template: "%s · N2Watch" },
  description: "Too much to watch. Too little time.",
};

// "cover" lets the page reach the screen's edges; the shell pads for the safe areas.
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <PageShell>{children}</PageShell>
      </body>
    </html>
  );
}
