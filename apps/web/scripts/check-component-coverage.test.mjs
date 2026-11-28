import { expect, it } from "vitest";
import { resolve } from "node:path";
import { componentExports, unexecutedComponents } from "./check-component-coverage.mjs";

it("discovers exported function and arrow components without counting types or hooks", () => {
  const source = `export interface Props {}\nexport function Card() {}\nexport const Banner = () => null;\nexport function useCards() {}\nexport default function Page() {}`;
  expect(componentExports(source)).toEqual([
    { name: "Card", line: 2 },
    { name: "Banner", line: 3 },
    { name: "Page", line: 5 },
  ]);
});
it("fails for an imported component that never renders, or a component missing from the report", () => {
  const components = [
    { path: "src/Card.tsx", name: "Card", line: 1 },
    { path: "src/Banner.tsx", name: "Banner", line: 1 },
  ];
  const report = {
    [resolve("src/Card.tsx")]: {
      fnMap: { 0: { name: "Card", decl: { start: { line: 1 } } } },
      f: { 0: 0 },
    },
  };
  expect(unexecutedComponents(components, report)).toEqual(components);
  report[resolve("src/Card.tsx")].f[0] = 2;
  expect(unexecutedComponents(components, report)).toEqual([components[1]]);
});
it("anonymous arrow components are matched to their declaration instead of unrelated callbacks", () => {
  const components = [{ path: "src/Card.tsx", name: "Card", line: 4 }];
  const report = {
    [resolve("src/Card.tsx")]: {
      fnMap: { 0: { name: "(anonymous_0)", decl: { start: { line: 5 } } } },
      f: { 0: 1 },
    },
  };
  expect(unexecutedComponents(components, report)).toEqual(components);
  report[resolve("src/Card.tsx")].fnMap[0].decl.start.line = 4;
  expect(unexecutedComponents(components, report)).toEqual([]);
});
