import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";
async function check(directory) {
  const files = await readdir(directory, { withFileTypes: true });
  await Promise.all(
    files.map(async (file) => {
      const path = join(directory, file.name);
      if (file.isDirectory()) return check(path);
      if (!file.name.endsWith(".tsx") || file.name.includes(".test.")) return;
      const source = await readFile(path, "utf8");
      const declarations = [
        ...source.matchAll(/(?:export\s+(?:default\s+)?)?function\s+([A-Z]\w*)\s*\(/g),
      ];
      if (declarations.length > 1)
        throw new Error(
          `${path}: put each component in its own file (${declarations.map((m) => m[1]).join(", ")})`,
        );
    }),
  );
}
await check("src");
console.log("One component definition per file verified.");
