// Keep upstream notices available alongside the offline static export.
import { readFile, readdir, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join, relative, sep } from "node:path";

const require = createRequire(import.meta.url);
const notices = [];
for (const [name, filename] of [
  ["next", "license.md"],
  ["react", "LICENSE"],
  ["react-dom", "LICENSE"],
  ["scheduler", "LICENSE"],
]) {
  const resolveFrom =
    name === "scheduler"
      ? createRequire(require.resolve("react-dom/package.json"))
      : require;
  const manifest = resolveFrom.resolve(name + "/package.json");
  const { version } = JSON.parse(await readFile(manifest, "utf8"));
  const folder = dirname(manifest);
  notices.push([
    name + " " + version,
    await readFile(join(folder, filename), "utf8"),
  ]);
  if (name === "next") {
    const compiled = join(folder, "dist", "compiled");
    const files = (await readdir(compiled, { recursive: true })).sort();
    for (const path of files) {
      if (
        !/(^|[/\\])(license|licence|notice|copying)(\.(txt|md))?$/i.test(path)
      )
        continue;
      const absolute = join(compiled, path);
      notices.push([
        "next/" + relative(folder, absolute).split(sep).join("/"),
        await readFile(absolute, "utf8"),
      ]);
    }
  }
}
const output = notices
  .map(([name, text]) => name + "\n\n" + text.trimEnd())
  .join("\n\n");
await writeFile(
  new URL("../out/licenses/javascript.txt", import.meta.url),
  output + "\n",
);
