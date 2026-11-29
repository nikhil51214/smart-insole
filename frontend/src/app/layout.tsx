import type { Metadata } from "next";
import "@/styles/globals.css";
import { Providers } from "@/components/layout/providers";
import { AppShell } from "@/components/layout/app-shell";

export const metadata: Metadata = {
  title: "Smart Insole Analytics",
  description: "Sensor characterisation, signal processing, anomaly detection and drift compensation for BaTiO3 piezoelectric insole sensors.",
  icons: { icon: "/favicon.svg" },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body><Providers><AppShell>{children}</AppShell></Providers></body>
    </html>
  );
}
