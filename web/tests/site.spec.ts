import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { routes, revision } from "../content/site";
test("indexing matches the configured publication origin", async ({
  request,
}) => {
  const origin = process.env.AGAMA_SITE_ORIGIN;
  const robots = await (await request.get("/robots.txt")).text();
  const sitemap = await request.get("/sitemap.xml");
  if (!origin) {
    expect(robots).toContain("Disallow: /");
    expect(sitemap.status()).toBe(404);
    return;
  }
  expect(robots).toContain("Sitemap: " + origin + "/sitemap.xml");
  const xml = await sitemap.text();
  expect(xml.match(/<loc>/g)).toHaveLength(routes.length + 1);
  for (const path of ["/", ...routes.map((r) => "/" + r + "/")]) {
    expect(xml).toContain("<loc>" + origin + path + "</loc>");
    expect(await (await request.get(path)).text()).toContain(
      'rel="canonical" href="' + origin + path + '"',
    );
  }
});
test("compact screens keep the navigation and demo inside the viewport", async ({
  page,
}) => {
  for (const width of [320, 480, 768]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await page.evaluate(() => document.fonts.ready);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      String(width),
    ).toBe(true);
    const viewer = page.locator(".artStage img");
    await expect(viewer).toBeVisible();
    expect(
      await viewer.evaluate((img: HTMLImageElement) => img.naturalWidth),
    ).toBeGreaterThan(0);
  }
});
test("public routes are legible, accessible and internally connected", async ({
  page,
  request,
}) => {
  test.setTimeout(90000);
  const internal = new Set<string>();
  for (const route of ["", ...routes]) {
    const response = await page.goto(route ? "/" + route + "/" : "/");
    expect(response?.status()).toBe(200);
    await expect(page.locator("h1")).toHaveCount(1);
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await expect(page.locator('meta[name="description"]')).toHaveCount(1);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    expect(
      results.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
      route,
    ).toEqual([]);
    for (const href of await page
      .locator("a[href]")
      .evaluateAll((links) =>
        links.map((l) => (l as HTMLAnchorElement).getAttribute("href") || ""),
      )) {
      if (href.startsWith("/")) internal.add(href.split("#")[0]);
    }
  }
  for (const href of internal)
    expect((await request.head(href)).status(), href).toBe(200);
});
test("view a mesh, find its evidence, then reach download instructions", async ({
  page,
}) => {
  await page.goto("/");
  const tab = page.getByRole("button", { name: "Topology" });
  await tab.click();
  await expect(tab).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".artStage img")).toHaveAttribute(
    "src",
    "/work/dagger-topology.webp",
  );
  await page
    .getByRole("link", { name: "View fantasy dagger in the showcase" })
    .click();
  await expect(page).toHaveURL(/showcase\/#dagger$/);
  await expect(page.locator("#dagger")).toContainText("Offline demo");
  await page.locator(".get").click();
  await expect(
    page.getByRole("link", { name: "Download source ZIP" }),
  ).toHaveAttribute("href", new RegExp(revision + "\\.zip$"));
});
test("navigation and FAQ work with the keyboard", async ({ page }, info) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Skip to content" }),
  ).toBeFocused();
  if (info.project.name === "mobile") {
    await page.locator(".mobileNav summary").focus();
    await page.keyboard.press("Enter");
    await page
      .getByRole("navigation", { name: "Mobile navigation" })
      .getByText("Docs")
      .click();
  } else {
    await page.locator(".deskNav").getByText("Docs").click();
  }
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Documentation",
  );
  await page.getByRole("link", { name: "FAQ", exact: true }).click();
  const question = page.locator(".faq summary").first();
  await question.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".faq details").first()).toHaveAttribute(
    "open",
    "",
  );
});
test("legal drafts and account actions stay outside the public site", async ({
  request,
}) => {
  for (const path of [
    "/privacy-policy/",
    "/terms-of-service/",
    "/.private/legal/privacy-policy.html",
    "/account/",
    "/checkout/",
  ])
    expect((await request.get(path)).status(), path).toBe(404);
});

test("the static export includes upstream runtime and font notices", async ({
  request,
}) => {
  const licenses = await request.get("/licenses/javascript.txt");
  expect(licenses.ok()).toBe(true);
  const text = await licenses.text();
  for (const name of [
    "next ",
    "react ",
    "react-dom ",
    "scheduler ",
    "Copyright",
  ]) {
    expect(text).toContain(name);
  }
  const font = await request.get("/licenses/space-grotesk.txt");
  expect(await font.text()).toContain("SIL OPEN FONT LICENSE");
});
