import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./styles.css";
import { Footer, Header } from "../components/SiteFrame";
import { en } from "../content/site";
export const metadata: Metadata = {
  title: {
    default: "Agama AI — Your Autonomous 3D Artist",
    template: "%s · Agama AI",
  },
  description: en.hero.intro,
  applicationName: "Agama AI",
  robots: { index: Boolean(process.env.AGAMA_SITE_ORIGIN), follow: true },
};
export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang={en.locale}>
      <body>
        <a className="skip" href="#main">
          Skip to content
        </a>
        <Header action={en.headerAction} />
        <main id="main" tabIndex={-1}>
          {children}
        </main>
        <Footer />
      </body>
    </html>
  );
}
