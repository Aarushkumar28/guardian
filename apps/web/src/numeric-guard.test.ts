import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import ts from "typescript";
import { expect, it } from "vitest";
function literals(text: string) {
  const tree = ts.createSourceFile(
    "screen.tsx",
    text,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TSX,
  );
  const values: string[] = [];
  function visit(node: ts.Node) {
    if (ts.isNumericLiteral(node)) values.push(node.text);
    ts.forEachChild(node, visit);
  }
  visit(tree);
  return values;
}
it("rejects numeric literals in screen and shared UI components", () => {
  const roots = ["src/screens", "src/components"];
  const files = [
    ...roots.flatMap((dir) =>
      readdirSync(dir)
        .filter((n) => n.endsWith(".tsx"))
        .map((n) => join(dir, n)),
    ),
    "src/App.tsx",
  ];
  expect(
    files.flatMap((path) =>
      literals(readFileSync(path, "utf8")).map((value) => `${path}: ${value}`),
    ),
  ).toEqual([]);
});
it("detects embedded fabricated financial numbers", () =>
  expect(literals("const Screen=()=> <div>{12345.67}</div>")).toEqual([
    "12345.67",
  ]));
