import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import ts from "typescript";
import { expect, it } from "vitest";
const banned =
  /\b(protects|prevents|predicts|guarantees|hedge|safe|recommended|best|diversifies)\b/i;
const allowed = new Map([
  [
    "Model limitation: the static engine cannot represent trend-following convexity; the figure is unreliable in either direction. D is not a hedge.",
    "Explicit negative D limitation, required by the claims register.",
  ],
]);
function strings(text: string) {
  const tree = ts.createSourceFile(
    "ui.tsx",
    text,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TSX,
  );
  const values: string[] = [];
  function visit(n: ts.Node) {
    if (ts.isStringLiteral(n) || ts.isJsxText(n))
      values.push(n.text.replace(/\s+/g, " ").trim());
    ts.forEachChild(n, visit);
  }
  visit(tree);
  return values;
}
function violations(text: string) {
  return strings(text).filter((s) => banned.test(s) && !allowed.has(s));
}
it("rejects unsupported claims in production UI strings with only reasoned exact exceptions", () => {
  const files = [
    "src/App.tsx",
    "src/screens.ts",
    "src/api/client.ts",
    ...["src/screens", "src/components"].flatMap((dir) =>
      readdirSync(dir)
        .filter((f) => f.endsWith(".tsx"))
        .map((f) => join(dir, f)),
    ),
  ];
  expect(
    files.flatMap((file) =>
      violations(readFileSync(file, "utf8")).map((text) => ({ file, text })),
    ),
  ).toEqual([]);
});
it("detects unsupported claims, including negated promises without an explicit exception", () => {
  expect(
    violations('const text="Guardian prevents losses and is safe"'),
  ).toHaveLength(1);
  expect(violations('const text="D is a hedge"')).toHaveLength(1);
  expect([...allowed.values()].every((reason) => reason.length > 0)).toBe(true);
});
