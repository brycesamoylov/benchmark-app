import "@fontsource-variable/inter";
import "@fontsource-variable/rubik";
import "./globals.css";

import type { Metadata } from "next";

import { AppShell } from "@/components/app-shell";

export const metadata: Metadata = {
  metadataBase: new URL("http://localhost:8000"),
  title: "Benchmark | Aggregate Reporting",
  description: "Local aggregate assessment reporting",
  openGraph: {
    title: "Benchmark | Aggregate Reporting",
    description: "Local school portfolio decision support",
  },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
