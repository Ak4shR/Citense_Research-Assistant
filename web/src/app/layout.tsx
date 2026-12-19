import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { Providers } from "@/components/providers";
import "./globals.css";

// Self-hosted variable fonts (SIL Open Font License, see src/fonts)
const ui = localFont({
  src: "../fonts/schibsted-grotesk-latin-wght-normal.woff2",
  variable: "--font-ui",
  weight: "400 900",
  display: "swap",
});
const read = localFont({
  src: [
    { path: "../fonts/source-serif-4-latin-opsz-normal.woff2", style: "normal" },
    { path: "../fonts/source-serif-4-latin-opsz-italic.woff2", style: "italic" },
  ],
  variable: "--font-read",
  weight: "200 900",
  display: "swap",
});

export const metadata: Metadata = {
  title: { default: "Citense: research answers you can trace", template: "%s | Citense" },
  description:
    "Upload papers or add them from arXiv, ask questions and get answers where every sentence is checked against the page it cites. Reports, comparisons and citations for your literature.",
  applicationName: "Citense",
  openGraph: {
    title: "Citense: research answers you can trace",
    description: "Every sentence checked against the page it cites.",
    type: "website",
  },
};

export const viewport: Viewport = { themeColor: "#f4f6fa" };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" suppressHydrationWarning className={`${ui.variable} ${read.variable} h-full`}>
      <head>
        <script dangerouslySetInnerHTML={{ __html: `try{const t=localStorage.getItem("citense-theme");if(t==="dark"||t==="light")document.documentElement.dataset.theme=t}catch{}` }} />
      </head>
      <body className="min-h-full">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
