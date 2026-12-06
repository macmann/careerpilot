import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CareerPilot AI",
  description: "Your private career operations workspace.",
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" suppressHydrationWarning><body>
    <script dangerouslySetInnerHTML={{ __html:
      "try{document.documentElement.dataset.theme=localStorage.getItem('cp-theme')||'system'}catch{}" }} />
    {children}
  </body></html>;
}
