import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Wildberries Stock Sync",
  description: "Wildberries stock synchronization platform",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}