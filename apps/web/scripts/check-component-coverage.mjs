import { readdir, readFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

export function componentExports(source) {
  const declarations =
    /export\s+(?:default\s+)?(?:function\s+([A-Z]\w*)\s*\(|const\s+([A-Z]\w*)\s*=\s*(?:\(|function\b|(?:React\.)?(?:memo|forwardRef)\s*\())/g;
  return [...source.matchAll(declarations)].map((match) => ({
    name: match[1] ?? match[2],
    line: source.slice(0, match.index).split("\n").length,
  }));
}

export function unexecutedComponents(components, coverage) {
  return components.filter(({ path, name, line }) => {
    const file = coverage[resolve(path)];
    if (!file) return true;
    return !Object.entries(file.fnMap).some(
      ([id, fn]) =>
        (fn.name === name || (fn.name.startsWith("(anonymous") && fn.decl.start.line === line)) &&
        file.f[id] > 0,
    );
  });
}

async function inventory(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const components = await Promise.all(
    entries.map(async (entry) => {
      const path = join(directory, entry.name);
      if (entry.isDirectory()) return inventory(path);
      if (path.endsWith(".tsx") && !/\.(?:test|spec)\.tsx$/.test(path)) {
        return componentExports(await readFile(path, "utf8")).map((component) => ({
          path,
          ...component,
        }));
      }
      return [];
    }),
  );
  return components.flat();
}

export async function checkComponentCoverage(sourceDirectory, reportPath) {
  const components = await inventory(sourceDirectory);
  if (!components.length) throw new Error("No React components found; check the source directory.");
  const coverage = JSON.parse(await readFile(reportPath, "utf8"));
  const missing = unexecutedComponents(components, coverage);
  if (missing.length)
    throw new Error(
      `React components not executed by unit tests:\n${missing.map(({ path, name }) => `  ${path}: ${name}`).join("\n")}`,
    );
  return components.length;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const count = await checkComponentCoverage(
    "src",
    process.argv[2] ?? "coverage/coverage-final.json",
  );
  console.log(
    `All ${count} React component functions executed by unit tests. This checks component coverage, not 100% branch coverage.`,
  );
}
