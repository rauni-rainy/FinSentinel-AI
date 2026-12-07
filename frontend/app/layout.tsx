import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "FinSentinel AI | Investigator Cockpit",
  description: "High-density investigation triage portal",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="antialiased bg-slate-950 text-slate-50 overflow-hidden h-screen">
        {children}
      </body>
    </html>
  );
}
