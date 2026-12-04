import { notFound } from "next/navigation";
import { en, routes, type Route } from "../../content/site";
import { pages } from "../../content/en/Pages";
import { PageTitle } from "../../components/ui";
import { metadataFor } from "../../content/metadata";
export const dynamicParams = false;
export function generateStaticParams() {
  return routes.map((section) => ({ section }));
}
async function sectionOf(params: Promise<{ section: string }>) {
  const { section } = await params;
  if (!routes.includes(section as Route)) notFound();
  return section as Route;
}
export async function generateMetadata({
  params,
}: {
  params: Promise<{ section: string }>;
}) {
  return metadataFor(await sectionOf(params));
}
export default async function Section({
  params,
}: {
  params: Promise<{ section: string }>;
}) {
  const key = await sectionOf(params);
  const copy = en.pages[key];
  const Content = pages[key];
  return (
    <div className="shell interior">
      <PageTitle
        label={
          ["features", "showcase", "pricing", "download"].includes(key)
            ? "Product"
            : "Resources"
        }
        {...copy}
      />
      <Content />
    </div>
  );
}
