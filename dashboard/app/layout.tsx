import type { Metadata } from "next";

import { Header } from "@/components/Header";
import { Sidebar } from "@/components/Sidebar";
import "./globals.css";

export const metadata: Metadata = {
  title: "Autonomous SRE Control Plane",
  description: "Evidence-driven incident operations dashboard",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <div className="app-shell">
          <Sidebar />
          <div className="main"><Header /><main className="content">{children}</main></div>
        </div>
      </body>
    </html>
  );
}
