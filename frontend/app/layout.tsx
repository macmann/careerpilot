import type { Metadata } from "next";
import "./globals.css";

const description = "Discover relevant jobs, review your match, and prepare applications in your private career workspace.";

export const metadata: Metadata = {
  title: "JobRovo",
  applicationName: "JobRovo",
  description,
  icons: { icon: "/brand/favicon.ico", apple: "/brand/apple-touch-icon.png" },
  openGraph: { title: "JobRovo — AI Career Agent", description, siteName: "JobRovo", type: "website" },
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" suppressHydrationWarning><body>
    <script dangerouslySetInnerHTML={{ __html:
      "try{document.documentElement.dataset.theme=localStorage.getItem('cp-theme')||'system'}catch{}" }} />
    {children}
  </body></html>;
}
