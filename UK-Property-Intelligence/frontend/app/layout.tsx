import "./globals.css";
import Link from "next/link";
import type { ReactNode } from "react";

export const metadata = {
  title: "UK Property Intelligence",
  description: "Discover, analyse and rank UK property investment opportunities",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en-GB">
      <body>
        <header className="nav">
          <strong>UK Property Intelligence</strong>
          <Link href="/">Dashboard</Link>
          <Link href="/analyse">Analyse a property</Link>
          <Link href="/saved">Saved searches &amp; alerts</Link>
          <Link href="/providers">Data sources</Link>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
