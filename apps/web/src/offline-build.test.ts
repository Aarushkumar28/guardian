// @ts-expect-error The build guard is a small plain-JavaScript CLI module.
import { externalReferences } from "../scripts/verify-offline.mjs";
import { expect, it } from "vitest";
it("rejects external assets and requests, including requests to a diagnostic-only origin", () => {
  for (const source of [
    '<script src="https://cdn.example/app.js">',
    '@import "https://fonts.example/font.css"',
    'fetch("https://analytics.example/track")',
    'fetch("https://react.dev/errors/1")',
  ])
    expect(externalReferences(source).length).toBeGreaterThan(0);
});
it("allows relative assets and inert DOM namespace/React diagnostic identifiers", () => {
  expect(externalReferences('<script src="/assets/app.js">')).toEqual([]);
  expect(
    externalReferences(
      'const ns="http://www.w3.org/2000/svg";const diagnostic="https://react.dev/errors/"',
    ),
  ).toEqual([]);
});

it("ignores inert license comments but rejects a matching executable request", () => {
  expect(externalReferences("/*! tool (https://tailwindcss.com) */")).toEqual(
    [],
  );
  expect(externalReferences('fetch("https://tailwindcss.com")')).not.toEqual(
    [],
  );
});

it("declares a local favicon asset so production does not request missing favicon.ico", async () => {
  const { readFileSync, existsSync } = await import("node:fs");
  const html = readFileSync("index.html", "utf8");
  const href = html.match(/<link\s+rel="icon"[^>]*href="([^"]+)"/)?.[1];
  expect(href).toBeTruthy();
  expect(href?.startsWith("/")).toBe(true);
  expect(existsSync(`public${href}`)).toBe(true);
});

it("allows the bundled chart attribution navigation URL but rejects requests to it", () => {
  const attribution =
    "https://www.tradingview.com/?utm_medium=lwc-link&utm_campaign=lwc-chart";
  expect(externalReferences(`const attribution="${attribution}"`)).toEqual([]);
  expect(externalReferences(`fetch("${attribution}")`).length).toBeGreaterThan(
    0,
  );
  expect(
    externalReferences(`const cdn="https://www.tradingview.com/chart.js"`)
      .length,
  ).toBeGreaterThan(0);
});
