# Agama AI commercial website

This is the English product site for the pre-alpha Blender extension. It uses Next.js App Router and TypeScript to render complete HTML at build time. Assets, fonts and navigation are local to the export. The material/topology viewer hydrates a small client component. The public export contains no customer data. Local account pages are served by the account-enabled Python host.

## Develop and preview

Use Node 24 and pnpm 11.25.0. Run these commands from `web/`.

```sh
pnpm install --frozen-lockfile
pnpm dev
```

The dev server binds to loopback. To check the distributable site locally:

```sh
pnpm check:format
pnpm typecheck
pnpm build
pnpm preview
```

Open **http://127.0.0.1:4173/**. Only the contents of `out/` are suitable for hosting. The build creates nine public pages, a 404 page, local font files and images. It does not deploy. The Download page links to a pinned source archive with corresponding build instructions. A public binary release is a separate owner decision.

## Browser and accessibility checks

```sh
pnpm exec playwright install chromium
pnpm test
```

The Playwright suite serves the built export and checks desktop and mobile Chromium, navigation, source-download destination, the model view switch, keyboard operation, local links, legal exclusions and automated WCAG A/AA rules on the public pages. To use an installed Edge or Chrome, set `PLAYWRIGHT_CHANNEL` to `msedge` or `chrome`. Automated checks cover specific rules and flows. Screen-reader testing with artists and additional browsers remains valuable.

## Public routes and editorial ownership

The home page and eight named sections cover Features, Showcase, Pricing, Download, Documentation, FAQ, Changelog and Contact. Public titles, descriptions, navigation targets and development evidence live in `content/site.ts`. English page bodies are in `content/en/`. Share a translated dictionary with the same type, provide translated editorial components and add locale-prefixed routes and alternate URLs when introducing another language. UI primitives and CSS design tokens are shared. Keep the launch locale in sync with the document language.

The site header accepts the current primary navigation action from the locale configuration. Set `AGAMA_ACCOUNTS_ENABLED=1` during the build to link to the local dashboard at `/account/`. Serve that build with the account-enabled host. [Account setup](../docs/accounts.md) Keep the public static export independent of customer state.

A build without `AGAMA_SITE_ORIGIN` requests no indexing. For an approved public origin, set the variable to the bare HTTPS origin at build time. The build emits absolute canonical links, social preview metadata, robots rules and a sitemap containing only public routes. No domain has been selected.

## Private legal review

```sh
pnpm review:legal
```

Open the two printed local HTML paths to review Privacy Policy and Terms of Service. The command creates private editorial worksheets in `.private/legal/` and preserves existing edits. Neither the application nor the build reads this directory. Keep completed drafts outside version control. Operator identity, contact, processing and retention details, commercial terms and legal review are pending. Public legal routes require a separate approval and code change.

## Licensing and evidence

The original artwork uses Agama demo or acceptance assets. [Artwork sources](ARTWORK.md) documents what the pipeline generated and where editorial presentation was added. The website does not change the Blender extension's GPL boundary. The web code has no separately approved distribution license. Next.js, React and React DOM use the MIT license. TypeScript uses Apache-2.0. The self-hosted Space Grotesk font uses the SIL Open Font License and its notice accompanies the export. The build also copies upstream JavaScript runtime notices to `/licenses/javascript.txt`. The RC dependency inventory records publisher declarations for the locked dependency graph. [License review](../docs/release-audit.md#licensing-review) Audit dependencies and any changed assets before a public launch.
