import { writeFile } from "node:fs/promises";
import { routes } from "../content/site.ts";
const origin = process.env.AGAMA_SITE_ORIGIN;
const out = new URL("../out/", import.meta.url);
let robots = "User-agent: *\nDisallow: /\n";
if (origin) {
  const url = new URL(origin);
  if (
    url.protocol !== "https:" ||
    url.origin !== origin ||
    url.username ||
    url.password
  )
    throw Error("AGAMA_SITE_ORIGIN must be a bare approved HTTPS origin");
  const paths = ["/", ...routes.map((r) => "/" + r + "/")];
  const xml =
    '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
    paths
      .map((path) => "<url><loc>" + origin + path + "</loc></url>")
      .join("") +
    "</urlset>";
  await writeFile(new URL("sitemap.xml", out), xml);
  robots = "User-agent: *\nAllow: /\nSitemap: " + origin + "/sitemap.xml\n";
}
await writeFile(new URL("robots.txt", out), robots);
