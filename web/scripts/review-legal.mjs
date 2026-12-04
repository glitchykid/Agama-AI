// Local editorial pages. Existing edits are preserved and this directory is never a build input.
import { mkdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
const folder = new URL("../.private/legal/", import.meta.url);
await mkdir(folder, { recursive: true });
for (const [slug, title, sections] of [
  [
    "privacy-policy",
    "Privacy Policy",
    [
      [
        "Operator and inquiries",
        "Supply the verified operator identity, applicable jurisdiction and private contact channel.",
      ],
      [
        "Data map",
        "Confirm how the future website host handles access logs. Document the separate Blender, development service and optional provider flows, including user choices for shared images.",
      ],
      [
        "Retention and user choices",
        "Verify processor agreements, lawful bases where applicable, retention periods, deletion procedures and regional rights before writing the public policy.",
      ],
    ],
  ],
  [
    "terms-of-service",
    "Terms of Service",
    [
      [
        "Parties and scope",
        "Identify the contracting entity, eligible territories and contact details. Confirm which provisions apply to the independent online service.",
      ],
      [
        "Extension and user work",
        "Review the GPL source distribution boundary, user asset ownership and applicable third-party components.",
      ],
      [
        "Commercial terms",
        "Obtain reviewed subscription terms, support obligations, cancellation, refunds, governing law and effective date before publication.",
      ],
    ],
  ],
]) {
  const html =
    '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="robots" content="noindex,nofollow"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' +
    title +
    " — Private draft</title><style>body{font:17px/1.55 system-ui;max-width:720px;margin:6vh auto;padding:20px;background:#121513;color:#ecefe7}small{color:#d3fc74}section{border-top:1px solid #465044}</style><main><small>PRIVATE EDITORIAL DRAFT</small><h1>" +
    title +
    "</h1><p>For internal review. Operator details and legal approval are pending.</p>" +
    sections
      .map(([h, p]) => "<section><h2>" + h + "</h2><p>" + p + "</p></section>")
      .join("") +
    "</main></html>";
  const file = new URL(slug + ".html", folder);
  try {
    await writeFile(file, html, { flag: "wx" });
  } catch (error) {
    if (error.code !== "EEXIST") throw error;
  }
  console.log(fileURLToPath(file));
}
