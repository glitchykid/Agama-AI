import type { Metadata } from "next";
import { en, type Route } from "./site";
export function metadataFor(route?: Route): Metadata {
  const title = route
    ? en.pages[route].title
    : "Agama AI — Your Autonomous 3D Artist";
  const description = route ? en.pages[route].intro : en.hero.intro;
  const origin = process.env.AGAMA_SITE_ORIGIN;
  const url = origin
    ? new URL(route ? "/" + route + "/" : "/", origin).href
    : undefined;
  return {
    title,
    description,
    alternates: url ? { canonical: url } : undefined,
    openGraph: {
      type: "website",
      locale: "en_US",
      siteName: "Agama AI",
      title,
      description,
      url,
      ...(origin
        ? { images: [new URL("/work/dagger-studio.webp", origin).href] }
        : {}),
    },
  };
}
